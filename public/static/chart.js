const fleet=JSON.parse(document.querySelector('#fleet-data').textContent);
const canvas=document.querySelector('#occupancy');
canvas.parentElement.style.height=Math.max(200,fleet.length*25+80)+'px';
new Chart(canvas,{type:'bar',data:{labels:fleet.map(r=>r.route),datasets:[
 {label:'Reserved',data:fleet.map(r=>r.occupied),backgroundColor:'#225f50'},
 {label:'Available',data:fleet.map(r=>r.available),backgroundColor:'#c6d6d0'}]},
 options:{animation:false,indexAxis:'y',maintainAspectRatio:false,scales:{x:{stacked:true,beginAtZero:true},y:{stacked:true}}}});
