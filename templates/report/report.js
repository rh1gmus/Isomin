(function(){var t=document.getElementById('tip');
function show(e,el){t.textContent=el.getAttribute('data-tip');t.style.display='block';var r=el.getBoundingClientRect();
var x=e&&e.clientX!==undefined&&e.type!=='focus'?e.clientX+14:r.right+8,y=e&&e.clientY!==undefined&&e.type!=='focus'?e.clientY+14:r.top;
t.style.left=Math.min(x,innerWidth-t.offsetWidth-10)+'px';t.style.top=Math.min(y,innerHeight-t.offsetHeight-10)+'px'}
document.querySelectorAll('[data-tip]').forEach(function(el){el.addEventListener('pointermove',function(e){show(e,el)});
el.addEventListener('pointerleave',function(){t.style.display='none'});el.addEventListener('focus',function(e){show(e,el)});
el.addEventListener('blur',function(){t.style.display='none'})});
var b=document.getElementById('theme'),k='isomin-report-theme',s=localStorage.getItem(k);if(s)document.documentElement.dataset.theme=s;
b.addEventListener('click',function(){var d=document.documentElement,cur=d.dataset.theme||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');
var n=cur==='dark'?'light':'dark';d.dataset.theme=n;localStorage.setItem(k,n)})})();
