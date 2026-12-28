import logging
import random
import smtplib
from email.message import EmailMessage
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, SimpleQueue


class Emailer:
    """Sends emails on background threads, so that a request never waits for
    the mail server. Emails that a user is waiting for to sign in (urgent) have
    threads of their own, so that a backlog of other emails cannot delay them.
    """

    URGENT_THREADS = 8
    OTHER_THREADS = 4
    # For send_batch. Some mail servers allow an account only a few connections
    # at a time (Microsoft 365: 3), and sign-in emails need theirs.
    BATCH_CONNECTIONS = 2
    BATCH_MAX_FAILURES = 5
    # Seconds to wait for each reply of the mail server. Without it, a server
    # that stops replying would hold the threads forever.
    SMTP_TIMEOUT = 30

    def __init__(self, config=None) -> None:
        """C'tor for the class. Ooptionally, it allows
        specifying a dict of settings which will be used
        to connect to the email server.

        Args:
            config (dict, optional): Email server connection settings.
            Defaults to None.
        """
        if config:
            self.config = config
            logging.info("Created emailer with config.")
        self.urgent_executor = ThreadPoolExecutor(self.URGENT_THREADS)
        self.executor = ThreadPoolExecutor(self.OTHER_THREADS)
        # The emails not sent yet; each leaves the set when it is done.
        self.pending_tasks = set()
        logging.info("Created TPE for emailer.")
    
    
    def configure(self, config):
        """Configures the email server connection settings.

        Args:
            config (dict): Email server connection params.
        """
        self.config = config
        logging.info("Configured emailer.")
    

    def send_mail(self, to, subject, body, attachment=None,
                att_file_name=None, use_executor=True, urgent=False, on_failure=None):
        """[summary]

        Args:
            to (str): Comma-separated list of email recipients.
            subject (str): Subject of the email message to send.
            body (str): Email text to go into the message body.
            attachment (Any, optional): Attachment data. Defaults to None.
            att_file_name (str, optional): Name of the attachment file. Defaults to None.
            use_executor (bool, optional): Whether to send email syncronously,
            or via a separate thread. Defaults to True.
            urgent (bool, optional): Whether a user is waiting for the email
            to sign in. Defaults to False.
            on_failure (callable, optional): Called without arguments if the
            email could not be sent, on the thread that tried to send it.
        """
        args = (self.config["dryrun"], self.config["user"], self.config["password"],
                self.config["host"], self.config["port"], to, subject, body,
                attachment, att_file_name, on_failure)
        if use_executor:
            fut = (self.urgent_executor if urgent else self.executor).submit(
                self._send_mail, *args)
            self.pending_tasks.add(fut)
            fut.add_done_callback(self.pending_tasks.discard)
            logging.debug("Pending emails {0}".format(len(self.pending_tasks)))
        else:
            self._send_mail(*args)


    def send_batch(self, emails, on_sent):
        """Sends many emails on BATCH_CONNECTIONS connections of its own, each
        kept open for many emails, and returns when it is done. An email that
        fails is logged and not tried again: the mail server may have accepted
        it although its reply did not come. A connection gives up after
        BATCH_MAX_FAILURES failures in a row, e.g. when the mail server is down
        or refuses more emails for the day.

        Args:
            emails (list): (key, to, subject, body) of each email.
            on_sent (callable): Called with the key of each email that the mail
            server has accepted, on the thread that sent it.
        """
        # In random order: a group of wrong addresses that always came first
        # would make the connections give up before the others' turn.
        emails = random.sample(emails, len(emails))
        todo = SimpleQueue()
        for email in emails:
            todo.put(email)
        with ThreadPoolExecutor(self.BATCH_CONNECTIONS) as pool:
            for fut in [pool.submit(self._send_from_queue, todo, on_sent)
                        for _ in range(self.BATCH_CONNECTIONS)]:
                fut.result()


    def _send_from_queue(self, todo, on_sent):
        cfg = self.config

        def connect():
            return self._connect(cfg["host"], cfg["port"], cfg["user"], cfg["password"])

        smtp, failures = None, 0
        while failures < self.BATCH_MAX_FAILURES:
            try:
                key, to, subject, body = todo.get_nowait()
            except Empty:
                break
            try:
                if cfg["dryrun"]:
                    self._send_mail(True, None, None, None, None, to, subject, body)
                else:
                    msg = self._message(to, subject, body)
                    # Mail servers close a connection after some emails
                    if smtp and not self._is_open(smtp):
                        smtp.close()
                        smtp = None
                    if not smtp:
                        smtp = connect()
                    smtp.send_message(msg)
                on_sent(key)
                failures = 0
            except Exception:
                logging.exception("Error when sending Email.")
                failures += 1
        if smtp:
            smtp.close()


    def _is_open(self, smtp):
        try:
            return smtp.noop()[0] == 250
        except smtplib.SMTPException:
            return False


    def _connect(self, host, port, user, password):
        smtp = smtplib.SMTP(host, port, timeout=self.SMTP_TIMEOUT)
        try:
            smtp.starttls()
            smtp.login(user, password)
            return smtp
        except Exception:
            smtp.close()
            raise


    def _message(self, to, subject, body):
        msg = EmailMessage()
        msg.set_content(body)
        msg['Subject'] = subject
        msg['From'] = "AcadStack System <{}>".format(
            self.config.get("from") or self.config["user"])
        msg['To'] = to
        return msg


    def _send_mail(self, is_fake, user, password, host, port, to, 
                    subject, body, attachment=None, 
                    attach_name=None, on_failure=None):
        try:
            if is_fake:
                logging.info(f"Sending (DRYRUN) email to {to}. Subject: {subject}. "
                             f"Attachment file name: {attach_name}")
                # May hold a sign-in code or reset key, so only for development
                logging.debug(f"Body of the (DRYRUN) email to {to}:\n{body}")
                return

            msg = self._message(to, subject, body)
            if attachment:
                msg.add_attachment(attachment, filename=(attach_name or "attached_file"))

            with self._connect(host, port, user, password) as s:
                s.send_message(msg)

        except Exception as ex:
            msg = "Error when sending Email."
            logging.exception(msg)
            if on_failure:
                try:
                    on_failure()
                except Exception:
                    logging.exception("Error when handling the failure to send an email.")
