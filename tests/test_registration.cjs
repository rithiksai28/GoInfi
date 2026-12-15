const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {test} = require('node:test');

test('registration feedback follows the server password policy', () => {
  function field() {
    return {
      value: '', error: '',
      addEventListener(event, handler) { this[event] = handler; },
      setCustomValidity(message) { this.error = message; }
    };
  }
  const password = field(), confirm = field();
  const form = field();
  form.elements = {password};
  form.reportValidity = () => !password.error && !confirm.error;
  confirm.form = form;
  const warning = {}, mismatch = {};
  const elements = {'input[name="confirm"]': confirm, '#password-feedback': warning, '#confirm-feedback': mismatch};
  const document = {querySelector: key => elements[key], querySelectorAll: () => [], addEventListener() {}};
  vm.runInNewContext(fs.readFileSync('public/static/app.js', 'utf8'), {document, window: {addEventListener() {}}});
  password.value = 'short';
  password.input();
  assert.match(warning.textContent, /at least 10/);
  let blocked = false;
  form.submit({preventDefault() { blocked = true; }});
  assert.ok(blocked);
  password.value = '😀'.repeat(10);
  password.input();
  assert.equal(warning.textContent, '');
  confirm.value = 'different';
  confirm.input();
  assert.match(mismatch.textContent, /do not match/);
  confirm.value = password.value;
  confirm.input();
  assert.ok(form.reportValidity());
  password.value = 'a'.repeat(201);
  password.input();
  assert.match(warning.textContent, /at most 200/);
});
