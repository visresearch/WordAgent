<template>
  <svg aria-hidden="true" focusable="false">
    <use :href="`${sprite}#${name}`" />
  </svg>
</template>

<script setup>
import sprite from '../assets/icons/ui.svg';

defineProps({ name: { type: String, required: true } });
</script>
