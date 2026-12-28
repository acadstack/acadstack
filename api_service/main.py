# run.py

import os
from acadstack_app import create_app

app = create_app()

if __name__ == "__main__":
    import asyncio
    import logging
    import hypercorn.asyncio
    from hypercorn.config import Config

    config = Config()
    config.bind = [f"0.0.0.0:{os.environ.get('APP_PORT')}"]
    # A logger instead of a name: Hypercorn then adds no stderr handler of its
    # own, which would print each message twice.
    config.errorlog = logging.getLogger("hypercorn.error")
    asyncio.run(hypercorn.asyncio.serve(app, config))
