document.querySelector('.menu')?.addEventListener('click',event=>{
 const open=document.querySelector('aside').classList.toggle('open');
 event.currentTarget.setAttribute('aria-expanded',String(open));
});
document.querySelector('[data-toggle]')?.addEventListener('click',event=>{
 const input=event.target.previousElementSibling;
 input.type=input.type==='password'?'text':'password';
 event.target.textContent=input.type==='password'?'Show':'Hide';
});
document.querySelectorAll('form[data-confirm]').forEach(form=>form.addEventListener('submit',event=>{
 if(!window.confirm(form.dataset.confirm))event.preventDefault();
}));
document.querySelectorAll('[data-print]').forEach(button=>button.addEventListener('click',()=>{
 const pass=button.closest('.actions').previousElementSibling;
 document.body.classList.add('printing');
 pass.classList.add('selected');
 window.print();
 pass.classList.remove('selected');
 document.body.classList.remove('printing');
}));

document.addEventListener('submit', event => {
  const form = event.target;
  if (form.method !== 'post' || event.defaultPrevented) return;
  if (form.getAttribute('aria-busy') === 'true') {
    event.preventDefault();
    return;
  }
  form.setAttribute('aria-busy', 'true');
});

window.addEventListener('pageshow', () => {
  document.querySelectorAll('form[aria-busy]').forEach(form => form.removeAttribute('aria-busy'));
});
const confirmation = document.querySelector('input[name="confirm"]');
if (confirmation) {
  const password = confirmation.form.elements.password;
  function validatePasswords() {
    const length = Array.from(password.value).length;
    const warning = length < 10 ? 'Password must contain at least 10 characters.'
      : length > 200 ? 'Password must contain at most 200 characters.' : '';
    const mismatch = confirmation.value && password.value !== confirmation.value
      ? 'Passwords do not match.' : '';
    password.setCustomValidity(warning);
    confirmation.setCustomValidity(mismatch);
    document.querySelector('#password-feedback').textContent = warning;
    document.querySelector('#confirm-feedback').textContent = mismatch;
  }
  password.addEventListener('input', validatePasswords);
  confirmation.addEventListener('input', validatePasswords);
  confirmation.form.addEventListener('submit', event => {
    validatePasswords();
    if (!confirmation.form.reportValidity()) event.preventDefault();
  });
}
