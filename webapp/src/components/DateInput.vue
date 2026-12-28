<script>
export default {
    // rule: the field's vuelidate rule; error: a message to show, such as a broken date order.
    props: ['modelValue', 'rule', 'disabled', 'error', 'warning', 'min', 'max'],
    emits: ['update:modelValue']
}
</script>

<template>
    <input class="form-control" type="date" :disabled="disabled" :value="modelValue" :min="min" :max="max"
        @input="$emit('update:modelValue', $event.target.value)" />
    <div v-if="rule && rule.$invalid && rule.$dirty" class="text-danger">This date is required</div>
    <div v-if="error" class="text-danger">{{ error }}</div>
    <div v-if="warning" class="text-warning-emphasis small">{{ warning }}</div>
</template>
