import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import * as vue from 'vue';
import { compileScript, parse } from 'vue/compiler-sfc';
import { CHAT_ZOOM_OPTIONS } from '../../shared/js/uiZoom.mjs';

const file = new URL('../../shared/components/setting/SettingDropdown.vue', import.meta.url);
const { descriptor } = parse(readFileSync(file, 'utf8'));
const script = compileScript(descriptor, { id: 'dropdown-test' }).content;
const render = vue.compile(descriptor.template.content);

test('a host blur before click leaves the zoom option under the pointer until selection', t => {
  const document = new EventTarget();
  const context = { ...vue, document, onMounted: fn => fn(), onBeforeUnmount: fn => t.after(fn) };
  vm.runInNewContext(script.replace(/^import .*;$/gm, '').replace('export default', 'globalThis.component ='), context);
  const props = vue.reactive({
    id: 'initial-chat-zoom',
    modelValue: 1.5,
    options: CHAT_ZOOM_OPTIONS.map(value => ({ value, label: `${value * 100}%` }))
  });
  const state = context.component.setup(props, {
    expose() {},
    emit(name, value) {
      assert.equal(name, 'update:modelValue');
      props.modelValue = value;
    }
  });
  state.picker.value = { contains: () => false };
  state.trigger.value = { focus() {} };
  const bindings = vue.proxyRefs({ ...vue.toRefs(props), ...state });
  const view = () => render(bindings, []);
  const trigger = () => view().children[0];

  trigger().props.onClick();
  // Embedded browsers may take focus before sending the option's mouse events.
  view().props.onFocusout?.({ relatedTarget: null });
  assert.equal(trigger().props['aria-expanded'], true);
  const options = view().children[1].children[0].children;
  options.find(item => item.children === '125%').props.onClick(new Event('click'));
  assert.equal(props.modelValue, 1.25);
  assert.equal(trigger().children[0].children, '125%');
  assert.equal(trigger().props['aria-expanded'], false);

  for (const event of ['mousedown', 'focusin']) {
    trigger().props.onClick();
    document.dispatchEvent(new Event(event));
    assert.equal(trigger().props['aria-expanded'], false);
  }
});
