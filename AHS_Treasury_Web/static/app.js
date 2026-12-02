
const $ = (s, root=document) => root.querySelector(s);
const money = n => '৳' + Number(n || 0).toLocaleString('en-BD',{minimumFractionDigits:2,maximumFractionDigits:2});
let toastTimer;
function toast(message, bad=false){
  const el=$('#toast'); el.textContent=message; el.style.background=bad?'#a93440':'#172d53'; el.classList.add('show');
  clearTimeout(toastTimer); toastTimer=setTimeout(()=>el.classList.remove('show'),2600);
}
function escapeHtml(value){
  return String(value ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
async function api(url, options={}){
  const token=document.querySelector('meta[name="csrf-token"]')?.content || '';
  const headers={...(options.headers || {}),'Content-Type':'application/json','X-CSRFToken':token};
  const response=await fetch(url,{...options,headers});
  const result=await response.json().catch(()=>({ok:false,error:'Unexpected server response.'}));
  if(!response.ok || result.ok===false) throw new Error(result.error || 'Request failed.');
  return result;
}

function nextVoucher(kind){
  const prefix=kind==='received'?'RV':'PV';
  const target=kind==='received'?'#receivedRows':'#expenseRows';
  let max=0;
  document.querySelectorAll(`${target} .voucher`).forEach(el=>{
    const m=el.textContent.trim().match(new RegExp(`^${prefix}-(\\d+)$`,'i'));
    if(m) max=Math.max(max,Number(m[1]));
  });
  return `${prefix}-${String(max+1).padStart(3,'0')}`;
}

function rowMarkup(item, kind){
  const cls=kind==='received'?'green-text':'red-text';
  return `<tr data-id="${item.id}"><td>${escapeHtml(item.transaction_date)}</td><td><span class="voucher">${escapeHtml(item.voucher)}</span></td><td>${escapeHtml(item.description)}</td><td class="amount ${cls}">${money(item.amount)}</td><td class="action-col"><button class="delete-btn" data-delete="${item.id}" aria-label="Delete entry">×</button></td></tr>`;
}
function updateUI(data){
  $('#openingBalance').value=Number(data.report.opening_balance).toFixed(2);
  $('#reportedBy').value=data.report.reported_by;
  $('#totalReceived').textContent=money(data.total_received);
  $('#availableCash').textContent=money(data.available);
  $('#closingCash').textContent=money(Math.abs(data.closing));
  $('#resultStatus').textContent=data.closing < -0.000001?'NEED TO PAY':'REMAINING BALANCE';
  $('#resultIcon').textContent=data.closing < -0.000001?'↗':'✓';
  $('#resultCard').classList.toggle('negative',data.closing < -0.000001);
  $('#resultCard').classList.toggle('positive',data.closing >= -0.000001);
  $('#receivedChip').textContent=money(data.total_received);
  $('#expenseChip').textContent=money(data.total_expenses);
  $('#receivedTotalFoot').innerHTML=`Total received <b>${money(data.total_received)}</b>`;
  $('#expenseTotalFoot').innerHTML=`Total expenses <b>${money(data.total_expenses)}</b>`;
  $('#receivedCount').textContent=`${data.received.length} entries`;
  $('#expenseCount').textContent=`${data.expenses.length} entries`;
  $('#receivedRows').innerHTML=data.received.length?data.received.map(x=>rowMarkup(x,'received')).join(''):'<tr class="empty-row"><td colspan="5">No receipts yet. Add the first one above.</td></tr>';
  $('#expenseRows').innerHTML=data.expenses.length?data.expenses.map(x=>rowMarkup(x,'expense')).join(''):'<tr class="empty-row"><td colspan="5">No expenses yet. Add the first one above.</td></tr>';
  $('#exportBtn').href=`/export/${data.report.report_date}.csv`;
}
async function refresh(){
  const date=$('#reportDate').value;
  const response=await fetch(`/?date=${encodeURIComponent(date)}`);
  if(!response.ok){toast('Could not load this report date.',true);return;}
  const html=await response.text();
  const parsed=new DOMParser().parseFromString(html,'text/html');
  // Reload only when switching dates; the server-rendered page is the source of truth.
  if(date!==document.body.dataset.currentDate){window.location.href=`/?date=${encodeURIComponent(date)}`;}
}
$('#reportDate').addEventListener('change',()=>{window.location.href=`/?date=${encodeURIComponent($('#reportDate').value)}`;});
$('#saveReport').addEventListener('click',async()=>{
  try{
    await api('/api/report',{method:'POST',body:JSON.stringify({report_date:$('#reportDate').value,reported_by:$('#reportedBy').value,opening_balance:$('#openingBalance').value})});
    toast('Report details saved.');
    const r=await fetch(`/api/report-data?date=${encodeURIComponent($('#reportDate').value)}`);
    if(r.ok) updateUI(await r.json());
  }catch(e){toast(e.message,true);}
});
$('#openingBalance').addEventListener('change',()=>$('#saveReport').click());
$('#reportedBy').addEventListener('change',()=>$('#saveReport').click());

for(const form of [$('#receivedForm'),$('#expenseForm')]){
  const kind=form.dataset.kind;
  form.querySelector('[name=voucher]').value=nextVoucher(kind);
  form.addEventListener('submit',async e=>{
    e.preventDefault();
    const f=new FormData(form);
    const kind=form.dataset.kind;
    const voucher=f.get('voucher').trim();
    const amount=Number(f.get('amount'));
    if(!voucher || !f.get('description').trim() || !Number.isFinite(amount) || amount<=0){toast('Please complete all fields with a positive amount.',true);return;}
    try{
      const result=await api('/api/transactions',{method:'POST',body:JSON.stringify({
        report_date:$('#reportDate').value,kind,transaction_date:f.get('transaction_date'),
        voucher,description:f.get('description'),amount
      })});
      updateUI(result.data); form.reset(); form.querySelector('[name=transaction_date]').value=$('#reportDate').value; form.querySelector('[name=voucher]').value=nextVoucher(kind);
      toast(kind==='received'?'Receipt added successfully.':'Expense added successfully.');
    }catch(err){toast(err.message,true);}
  });
}
document.addEventListener('click',async e=>{
  const button=e.target.closest('[data-delete]');
  if(!button)return;
  if(!confirm('Delete this transaction? This cannot be undone.'))return;
  try{
    const result=await api(`/api/transactions/${button.dataset.delete}`,{method:'DELETE'});
    updateUI(result.data);toast('Entry deleted.');
  }catch(err){toast(err.message,true);}
});
$('#resetBtn').addEventListener('click',async()=>{
  if(!confirm(`Reset all entries and opening balance for ${$('#reportDate').value}?`))return;
  try{
    const result=await api('/api/reset',{method:'POST',body:JSON.stringify({report_date:$('#reportDate').value})});
    updateUI(result.data);toast('This date has been reset.');
  }catch(err){toast(err.message,true);}
});
