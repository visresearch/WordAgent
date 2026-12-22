<template>
  <div ref="picker" class="dropdown-picker" @keydown.esc="close"
    @keydown.down.prevent="move(1)" @keydown.up.prevent="move(-1)">
    <button
      :id="id"
      ref="trigger"
      type="button"
      class="dropdown-trigger"
      :class="{ open }"
      aria-haspopup="listbox"
      :aria-expanded="open"
      :aria-controls="open ? id + '-options' : undefined"
      @click="open = !open"
    >
      <span>{{ selected?.label }}</span>
      <span class="dropdown-chevron" aria-hidden="true"></span>
    </button>
    <div v-if="open" :id="id + '-options'" ref="menu" class="dropdown-menu" role="listbox" :aria-labelledby="id">
      <button
        v-for="option in options"
        :key="option.value"
        type="button"
        class="dropdown-option"
        :class="{ selected: modelValue === option.value }"
        role="option"
        :aria-selected="modelValue === option.value"
        @pointerdown.stop
        @mousedown.stop.prevent
        @click.stop="select(option.value)"
      >
        {{ option.label }}
      </button>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';

const props = defineProps({
  id: { type: String, required: true },
  modelValue: { type: [String, Number], required: true },
  options: { type: Array, required: true }
});
const emit = defineEmits(['update:modelValue']);
const picker = ref(null);
const trigger = ref(null);
const menu = ref(null);
const open = ref(false);
const selected = computed(() => props.options.find(option => option.value === props.modelValue));

// Keep all options above the settings footer, including in short Office dialogs.
watch(menu, element => element?.scrollIntoView({ block: 'nearest' }));

function close() {
  open.value = false;
  trigger.value.focus();
}

function select(value) {
  emit('update:modelValue', value);
  close();
}

async function move(direction) {
  open.value = true;
  await nextTick();
  const items = Array.from(menu.value.children);
  const index = items.indexOf(document.activeElement);
  const next = index < 0 ? props.options.indexOf(selected.value) : (index + direction + items.length) % items.length;
  items[next]?.focus();
}

// The host can blur the trigger before delivering the click. Dismiss only
// when the user actually presses or focuses something outside this picker.
function onOutsideInteraction(event) {
  if (open.value && !picker.value.contains(event.target)) open.value = false;
}

onMounted(() => {
  document.addEventListener('mousedown', onOutsideInteraction);
  document.addEventListener('focusin', onOutsideInteraction);
});
onBeforeUnmount(() => {
  document.removeEventListener('mousedown', onOutsideInteraction);
  document.removeEventListener('focusin', onOutsideInteraction);
});
</script>

<style scoped>
.dropdown-picker {
  position: relative;
  width: 148px;
  flex-shrink: 0;
}

.dropdown-trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  height: 34px;
  padding: 0 11px;
  border: 1px solid var(--ui-line, #d8dce3);
  border-radius: 6px;
  background: var(--ui-panel, #fff);
  color: var(--ui-text, #333);
  font-size: 13px;
  cursor: pointer;
  text-align: left;
}

.dropdown-trigger:hover,
.dropdown-trigger:focus,
.dropdown-trigger.open {
  border-color: #667eea;
  outline: none;
  box-shadow: 0 0 0 2px rgba(102, 126, 234, 0.12);
}

.dropdown-chevron {
  width: 7px;
  height: 7px;
  margin: -3px 2px 0 10px;
  border-right: 1.5px solid #667085;
  border-bottom: 1.5px solid #667085;
  transform: rotate(45deg);
  transition: transform 0.16s ease;
}

.dropdown-trigger.open .dropdown-chevron {
  margin-top: 3px;
  transform: rotate(225deg);
}

.dropdown-menu {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 30;
  width: 100%;
  padding: 4px;
  border: 1px solid var(--ui-line, #d8dce3);
  border-radius: 6px;
  background: var(--ui-panel, #fff);
  box-shadow: 0 8px 20px rgba(31, 41, 55, 0.14);
  box-sizing: border-box;
}

.dropdown-option {
  display: block;
  width: 100%;
  min-height: 32px;
  padding: 7px 9px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--ui-text, #333);
  font-size: 13px;
  line-height: 18px;
  text-align: left;
  cursor: pointer;
}

.dropdown-option:hover,
.dropdown-option:focus {
  background: var(--ui-hover, #f3f5f9);
  outline: none;
}

.dropdown-option.selected {
  background: var(--ui-hover, #eef1ff);
  color: var(--ui-accent, #4f5fca);
  font-weight: 500;
}
</style>
