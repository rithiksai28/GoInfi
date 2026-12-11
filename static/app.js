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