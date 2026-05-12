const API = '';
let role = 'engineer';
let contracts = [];
let activeContractId = null;
let activeContract = null;
let wallets = [];
let wizardStep = 0;
let wizardData = { milestones: [] };

// ── Role ──────────────────────────────────────────────────────────────
function setRole(r) {
  role = r;
  document.getElementById('roleEngineer').classList.toggle('active', r === 'engineer');
  document.getElementById('roleClient').classList.toggle('active', r === 'client');
  const badge = document.getElementById('userBadge');
  if (activeContract) {
    const id = r === 'engineer' ? activeContract.engineer : activeContract.client;
    badge.textContent = id ? id.substring(0, 40) + '...' : 'No user';
  }
  refreshCurrentPage();
}

// ── Toast ──────────────────────────────────────────────────────────────
function toast(msg, type='info') {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = 'show ' + type;
  setTimeout(() => el.className = '', 3500);
}

// ── Modal ──────────────────────────────────────────────────────────────
function showModal(title, bodyHtml, buttons=[]) {
  document.getElementById('modalTitle').textContent = title;
  document.getElementById('modalBody').innerHTML = bodyHtml;
  const footer = document.getElementById('modalFooter');
  footer.innerHTML = '';
  buttons.forEach(b => {
    const btn = document.createElement('button');
    btn.className = 'btn ' + (b.cls || 'btn-ghost');
    btn.textContent = b.label;
    btn.onclick = b.fn;
    footer.appendChild(btn);
  });
  document.getElementById('modalBg').classList.add('show');
}
function closeModal() { document.getElementById('modalBg').classList.remove('show'); }
document.getElementById('modalBg').addEventListener('click', e => { if (e.target === document.getElementById('modalBg')) closeModal(); });

// ── Navigation ─────────────────────────────────────────────────────────
const GATED_PAGES = ['milestones', 'deliverables', 'invoices', 'change-orders'];

function navigate(page) {
  if (GATED_PAGES.includes(page) && activeContract) {
    const st = activeContract.status;
    const preActive = ['draft','pending_client_signature','pending_engineer_signature'];
    const pendingPay = st === 'pending_down_payment';
    if (preActive.includes(st)) {
      renderGatedPage(page, 'signature', activeContract);
      setActivePage(page);
      return;
    }
    if (pendingPay) {
      renderGatedPage(page, 'down_payment', activeContract);
      setActivePage(page);
      return;
    }
  }
  setActivePage(page);
  renderPage(page);
}

function setActivePage(page) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
  const pg = document.getElementById('page-' + page);
  if (pg) pg.classList.add('active');
  const nav = document.getElementById('nav-' + page);
  if (nav) nav.classList.add('active');
}

function renderGatedPage(page, reason, contract) {
  const divId = 'page-' + page;
  const el = document.getElementById(divId);
  const st = contract.status;
  let title, desc, actionHtml = '';

  if (reason === 'signature') {
    title = 'Contract Signatures Required';
    if (st === 'draft') {
      desc = 'The contract has been drafted. The engineer must review and sign first.';
      if (role === 'engineer') actionHtml = `<button class="btn btn-primary" onclick="navigate('contract')">Go to Contract to Sign</button>`;
      else actionHtml = `<div class="badge badge-amber">Waiting for engineer to sign</div>`;
    } else if (st === 'pending_client_signature') {
      desc = 'The engineer has signed. Awaiting client signature to proceed.';
      if (role === 'client') actionHtml = `<button class="btn btn-primary" onclick="navigate('contract')">Go to Contract to Sign</button>`;
      else actionHtml = `<div class="badge badge-amber">Waiting for client signature</div>`;
    } else if (st === 'pending_engineer_signature') {
      desc = 'The client has counter-proposed. Awaiting engineer signature.';
      if (role === 'engineer') actionHtml = `<button class="btn btn-primary" onclick="navigate('contract')">Go to Contract to Sign</button>`;
      else actionHtml = `<div class="badge badge-amber">Waiting for engineer review</div>`;
    }
  } else {
    title = 'Down Payment Required';
    const downAmt = (contract.terms?.down_payment_pct || 0) * contract.total_value;
    desc = `Both parties have signed. A down payment of $${downAmt.toLocaleString('en-US', {minimumFractionDigits:2})} is required to activate the contract.`;
    if (role === 'client') actionHtml = `<button class="btn btn-primary" onclick="navigate('payments')">Go to Payments to Pay</button>`;
    else actionHtml = `<div class="badge badge-amber">Waiting for client down payment</div>`;
  }

  el.innerHTML = `
    <div class="gate-overlay">
      <div class="gate-title">${title}</div>
      <div class="gate-desc">${desc}</div>
      ${actionHtml}
    </div>`;
}

function refreshCurrentPage() {
  const activePg = document.querySelector('.page.active');
  if (!activePg) return;
  const page = activePg.id.replace('page-','');
  navigate(page);
}

// ── API helpers ────────────────────────────────────────────────────────
async function api(method, path, body=null) {
  const opts = { method, headers: {'Content-Type':'application/json'} };
  if (body) opts.body = JSON.stringify(body);
  const r = await fetch(API + path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || data.message || r.statusText);
  return data;
}

// ── Load data ──────────────────────────────────────────────────────────
async function loadAll() {
  try {
    const [contractsData, chainData, walletsData] = await Promise.all([
      api('GET', '/api/contracts'),
      api('GET', '/api/blockchain/status'),
      api('GET', '/api/wallets'),
    ]);
    contracts = contractsData.contracts || [];
    wallets = walletsData.wallets || [];
    document.getElementById('chainLen').textContent = `${chainData.length} blocks`;
    document.getElementById('ipfsStatus').textContent = chainData.ipfs_available ? 'IPFS: live' : 'IPFS: simulated';

    if (contracts.length > 0 && !activeContractId) {
      await selectContract(contracts[0].contract_id);
    } else if (activeContractId) {
      await selectContract(activeContractId);
    }
    updateLockIcons();
    renderPage(document.querySelector('.page.active')?.id.replace('page-','') || 'overview');
  } catch(e) {
    toast('Load error: ' + e.message, 'error');
  }
}

async function selectContract(id) {
  try {
    const data = await api('GET', `/api/contracts/${id}`);
    activeContractId = id;
    activeContract = data.contract || data;
    const badge = document.getElementById('userBadge');
    const uid = role === 'engineer' ? activeContract.engineer : activeContract.client;
    badge.textContent = uid ? uid.substring(0,40)+'...' : '—';
    updateLockIcons();
  } catch(e) {
    toast('Failed to load contract: ' + e.message, 'error');
  }
}

function updateLockIcons() {
  const gated = ['milestones','deliverables','invoices','change-orders'];
  gated.forEach(p => {
    const lockEl = document.getElementById('lock-' + p);
    if (!lockEl) return;
    if (!activeContract) { lockEl.style.display='inline'; return; }
    const st = activeContract.status;
    const locked = ['draft','pending_client_signature','pending_engineer_signature','pending_down_payment'].includes(st);
    lockEl.style.display = locked ? 'inline' : 'none';
  });
}

// ── Page renderers ─────────────────────────────────────────────────────
function renderPage(page) {
  switch(page) {
    case 'overview':      renderOverview(); break;
    case 'contract':      renderContract(); break;
    case 'milestones':    renderMilestones(); break;
    case 'deliverables':  renderDeliverables(); break;
    case 'invoices':      renderInvoices(); break;
    case 'change-orders': renderChangeOrders(); break;
    case 'payments':      renderPayments(); break;
    case 'blockchain':    renderBlockchain(); break;
    case 'new-contract':  renderNewContractWizard(); break;
  }
}

// ── OVERVIEW ──────────────────────────────────────────────────────────
function renderOverview() {
  const c = activeContract;
  if (!c) {
    document.getElementById('contractBanner').innerHTML = `<div class="contract-banner info">No contract selected. <a href="#" onclick="navigate('new-contract');return false;">Create one</a>.</div>`;
    return;
  }
  renderContractBanner('contractBanner', c);
  document.getElementById('statStatus').innerHTML = statusBadge(c.status);
  document.getElementById('statValue').textContent = '$' + (c.total_value||0).toLocaleString('en-US', {minimumFractionDigits:2});
  const paid = (c.milestone_records || []).reduce((s,m) => s + (m.paid ? (m.payment_released||0) : 0), 0) + (c.down_payment_paid||0);
  document.getElementById('statPaid').textContent = '$' + paid.toLocaleString('en-US', {minimumFractionDigits:2});
  const total = (c.milestones || []).length;
  const approved = (c.milestone_records || []).filter(m => m.decision === 'approved').length;
  document.getElementById('statMs').textContent = `${approved}/${total}`;

  const curPanel = document.getElementById('currentMsPanel');
  const curMs = getCurrentMilestone(c);
  if (curMs) {
    const def = (c.milestones||[]).find(m => m.id === curMs.milestone_id) || {};
    curPanel.innerHTML = `
      <div style="font-weight:bold;font-size:14px;margin-bottom:4px;">${def.name || curMs.milestone_id}</div>
      <div style="color:#7f8c8d;font-size:11px;margin-bottom:8px;">${def.description||''}</div>
      <div style="display:flex;gap:16px;font-size:11px;">
        <span>Amount: <span class="amount-green">$${(def.payment_amount||0).toLocaleString('en-US',{minimumFractionDigits:2})}</span></span>
        <span>Est. days: ${def.estimated_days||'—'}</span>
        <span>Status: ${statusBadge(curMs.decision || (curMs.submitted?'submitted':'pending'))}</span>
      </div>`;
  } else if (c.status === 'completed') {
    curPanel.innerHTML = `<div class="empty-state" style="color:#27ae60">All milestones complete</div>`;
  } else {
    curPanel.innerHTML = `<div class="empty-state">No active milestone</div>`;
  }

  const tbl = document.getElementById('contractListTable');
  if (contracts.length === 0) {
    tbl.innerHTML = `<div class="empty-state">No contracts yet.</div>`;
  } else {
    tbl.innerHTML = `<table><thead><tr><th>ID</th><th>Project</th><th>Status</th><th>Value</th><th></th></tr></thead><tbody>` +
      contracts.map(ct => `
        <tr>
          <td class="hash">${ct.contract_id.substring(0,12)}...</td>
          <td>${ct.project_name}</td>
          <td>${statusBadge(ct.status)}</td>
          <td class="mono">$${(ct.total_value||0).toLocaleString('en-US',{minimumFractionDigits:2})}</td>
          <td><button class="btn btn-ghost btn-sm" onclick="selectContract('${ct.contract_id}').then(()=>{renderOverview()})">Select</button></td>
        </tr>`).join('') + `</tbody></table>`;
  }

  loadRecentActivity();
}

async function loadRecentActivity() {
  try {
    const data = await api('GET', '/api/blockchain/transactions?limit=8');
    const txs = data.transactions || [];
    const el = document.getElementById('recentActivity');
    if (txs.length === 0) { el.innerHTML = `<div class="empty-state">No transactions yet</div>`; return; }
    el.innerHTML = txs.map(tx => `
      <div style="padding:8px 12px;border-bottom:1px solid #ecf0f1;font-size:11px;">
        <div style="font-weight:bold;color:#2980b9;">${tx.tx_type}</div>
        <div style="color:#7f8c8d;">${tx.contract_id?.substring(0,12)||''}... &middot; ${timeAgo(tx.timestamp)}</div>
      </div>`).join('');
  } catch(e) {}
}

// ── CONTRACT PAGE ─────────────────────────────────────────────────────
function renderContract() {
  const el = document.getElementById('contractDetailContent');
  const banner = document.getElementById('contractDetailBanner');
  if (!activeContract) { el.innerHTML = `<div class="empty-state">Select a contract from Overview.</div>`; return; }
  const c = activeContract;
  renderContractBanner('contractDetailBanner', c);

  const terms = c.terms || {};
  const milestones = c.milestones || [];
  const sigs = c.signatures || {};
  const engSig = sigs['engineer'];
  const cliSig = sigs['client'];

  const canSign = (
    (role === 'engineer' && !engSig && ['draft','pending_engineer_signature'].includes(c.status)) ||
    (role === 'client' && !cliSig && c.status === 'pending_client_signature')
  );

  const canCounter = (
    (role === 'client' && c.status === 'pending_client_signature') ||
    (role === 'engineer' && c.status === 'pending_engineer_signature')
  );

  el.innerHTML = `
    <div class="grid-2">
      <div class="panel">
        <div class="panel-head"><h3>Contract Details</h3><span class="hash">${c.contract_id.substring(0,16)}...</span></div>
        <div class="panel-body">
          <div style="margin-bottom:12px;"><div style="font-size:16px;font-weight:bold;">${c.project_name}</div><div style="color:#7f8c8d;font-size:11px;margin-top:2px;">${terms.scope||''}</div></div>
          <div class="wallet-row"><span style="color:#7f8c8d;">Total Value</span><span class="amount amount-green">$${(c.total_value||0).toLocaleString('en-US',{minimumFractionDigits:2})}</span></div>
          <div class="wallet-row"><span style="color:#7f8c8d;">Down Payment</span><span class="amount amount-amber">${((terms.down_payment_pct||0)*100).toFixed(0)}%</span></div>
          <div class="wallet-row"><span style="color:#7f8c8d;">Governing Law</span><span>${terms.governing_law||'—'}</span></div>
          <div class="wallet-row"><span style="color:#7f8c8d;">IP Ownership</span><span>${terms.ip_ownership||'—'}</span></div>
          <div class="wallet-row"><span style="color:#7f8c8d;">Warranty Period</span><span>${terms.warranty_period_days||0} days</span></div>
          <div class="wallet-row"><span style="color:#7f8c8d;">Late Fee</span><span>${((terms.late_fee_pct_per_day||0)*100).toFixed(2)}%/day</span></div>
          <div class="wallet-row"><span style="color:#7f8c8d;">Payment Due</span><span>${terms.payment_due_days||30} days</span></div>
          <div class="wallet-row"><span style="color:#7f8c8d;">Revision Limit</span><span>${terms.revision_limit||3} per milestone</span></div>
          <div class="wallet-row"><span style="color:#7f8c8d;">Termination Fee</span><span>${((terms.termination_fee_pct||0)*100).toFixed(0)}%</span></div>
        </div>
      </div>
      <div>
        <div class="panel">
          <div class="panel-head"><h3>Signatures</h3></div>
          <div class="panel-body">
            <div style="font-size:11px;color:#7f8c8d;margin-bottom:8px;font-family:monospace;">Contract hash: ${(c.contract_hash||'').substring(0,24)}...</div>
            <div class="sig-slots">
              ${sigSlot('Engineer', c.engineer, engSig, c.contract_hash)}
              ${sigSlot('Client', c.client, cliSig, c.contract_hash)}
            </div>
            <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap;">
              ${canSign ? `<button class="btn btn-success" onclick="signContract()">Sign Contract</button>` : ''}
              ${canCounter ? `<button class="btn btn-ghost" onclick="showCounterPropose()">Counter-Propose</button>` : ''}
              ${c.status === 'active' || c.status === 'in_review' ? `<button class="btn btn-danger btn-sm" onclick="showTerminate()">Terminate</button>` : ''}
            </div>
          </div>
        </div>
        <div class="panel">
          <div class="panel-head"><h3>Amendment History</h3></div>
          <div class="panel-body" style="padding:0;">
            ${(c.amendment_history||[]).length === 0 ? `<div class="empty-state">No amendments</div>` :
              c.amendment_history.map(a => `
                <div style="padding:8px 12px;border-bottom:1px solid #ecf0f1;">
                  <div style="display:flex;justify-content:space-between;"><span class="badge badge-amber">Counter</span><span class="hash">${timeAgo(a.timestamp)}</span></div>
                  <div class="hash" style="margin-top:4px;">By: ${a.proposed_by}</div>
                </div>`).join('')}
          </div>
        </div>
      </div>
    </div>
    <div class="panel">
      <div class="panel-head"><h3>Milestone Schedule</h3></div>
      <div class="panel-body" style="padding:0;">
        <table>
          <thead><tr><th>#</th><th>Milestone</th><th>Description</th><th>Amount</th><th>%</th><th>Est. Days</th><th>Status</th></tr></thead>
          <tbody>
            ${milestones.sort((a,b)=>a.order-b.order).map((m,i) => {
              const rec = (c.milestone_records||[]).find(r => r.milestone_id === m.id) || {};
              const st = rec.decision === 'approved' ? 'approved' : rec.submitted ? 'submitted' : 'pending';
              return `<tr>
                <td class="mono">${i+1}</td>
                <td style="font-weight:bold;">${m.name}</td>
                <td style="color:#7f8c8d;font-size:11px;">${m.description||''}</td>
                <td class="amount amount-green">$${(m.payment_amount||0).toLocaleString('en-US',{minimumFractionDigits:2})}</td>
                <td class="mono">${((m.payment_pct||0)*100).toFixed(0)}%</td>
                <td class="mono">${m.estimated_days||'—'}</td>
                <td>${statusBadge(st)}</td>
              </tr>`;
            }).join('')}
          </tbody>
        </table>
      </div>
    </div>`;
}

function sigSlot(label, actor, sig, contractHash) {
  const signed = sig && sig.contract_hash === contractHash;
  const cls = signed ? 'signed' : 'pending';
  return `
    <div class="sig-slot ${cls}">
      <div class="slot-label">${label}</div>
      <div class="slot-name">${actor ? actor.substring(0,20)+'...' : '—'}</div>
      <div class="slot-status">
        ${signed ? `<span style="color:#27ae60;font-size:11px;">Signed</span>` : `<span style="color:#f39c12;font-size:11px;">Awaiting signature</span>`}
      </div>
      ${signed ? `<div class="slot-hash">${(sig.signature||'').substring(0,24)}...</div>` : ''}
    </div>`;
}

async function signContract() {
  const c = activeContract;
  const actorId = role === 'engineer' ? c.engineer : c.client;
  if (!confirm(`Sign contract as ${role}? This is cryptographically binding.`)) return;
  try {
    await api('POST', `/api/contracts/${c.contract_id}/sign`, { signer_id: actorId, role });
    toast('Contract signed successfully!', 'success');
    await selectContract(c.contract_id);
    updateLockIcons();
    renderContract();
  } catch(e) { toast('Sign failed: ' + e.message, 'error'); }
}

function showCounterPropose() {
  const c = activeContract;
  const terms = c.terms || {};
  showModal('Counter-Propose Terms', `
    <p style="color:#7f8c8d;font-size:11px;margin-bottom:14px;">Propose modified terms. The other party must re-sign.</p>
    <div class="form-row cols-2">
      <div class="form-group"><label>Down Payment %</label><input id="cp_down" type="number" step="1" min="0" max="50" value="${((terms.down_payment_pct||0)*100).toFixed(0)}"></div>
      <div class="form-group"><label>Late Fee %/day</label><input id="cp_late" type="number" step="0.01" value="${((terms.late_fee_pct_per_day||0.005)*100).toFixed(2)}"></div>
    </div>
    <div class="form-row cols-2">
      <div class="form-group"><label>Payment Due Days</label><input id="cp_due" type="number" value="${terms.payment_due_days||30}"></div>
      <div class="form-group"><label>Revision Limit</label><input id="cp_rev" type="number" value="${terms.revision_limit||3}"></div>
    </div>
    <div class="form-row">
      <div class="form-group"><label>Scope</label><textarea id="cp_scope">${terms.scope||''}</textarea></div>
    </div>
    <div class="form-row cols-2">
      <div class="form-group"><label>Governing Law</label><input id="cp_law" value="${terms.governing_law||''}"></div>
      <div class="form-group"><label>IP Ownership</label><input id="cp_ip" value="${terms.ip_ownership||''}"></div>
    </div>`,
    [
      { label: 'Cancel', cls: 'btn-ghost', fn: closeModal },
      { label: 'Submit Counter-Proposal', cls: 'btn-amber', fn: submitCounterPropose }
    ]
  );
}

async function submitCounterPropose() {
  const c = activeContract;
  const proposerId = role === 'engineer' ? c.engineer : c.client;
  const newTerms = {
    scope: document.getElementById('cp_scope').value,
    governing_law: document.getElementById('cp_law').value,
    ip_ownership: document.getElementById('cp_ip').value,
    down_payment_pct: parseFloat(document.getElementById('cp_down').value) / 100,
    late_fee_pct_per_day: parseFloat(document.getElementById('cp_late').value) / 100,
    payment_due_days: parseInt(document.getElementById('cp_due').value),
    revision_limit: parseInt(document.getElementById('cp_rev').value),
    warranty_period_days: c.terms?.warranty_period_days || 90,
    termination_fee_pct: c.terms?.termination_fee_pct || 0.1,
    notice_period_days: c.terms?.notice_period_days || 14,
  };
  try {
    await api('POST', `/api/contracts/${c.contract_id}/counter-propose`, {
      proposer_id: proposerId, role, terms: newTerms, milestones: c.milestones,
    });
    closeModal();
    toast('Counter-proposal submitted', 'success');
    await selectContract(c.contract_id);
    renderContract();
  } catch(e) { toast('Counter-propose failed: ' + e.message, 'error'); }
}

function showTerminate() {
  const c = activeContract;
  const actorId = role === 'engineer' ? c.engineer : c.client;
  const fee = ((c.terms?.termination_fee_pct||0.1)*100).toFixed(0);
  showModal('Terminate Contract', `
    <div class="contract-banner danger">Warning: Termination fee of ${fee}% applies.</div>
    <div class="form-group" style="margin-top:12px;"><label>Reason</label><textarea id="termReason" placeholder="State grounds for termination..."></textarea></div>`,
    [
      { label: 'Cancel', cls: 'btn-ghost', fn: closeModal },
      { label: 'Terminate Contract', cls: 'btn-danger', fn: async () => {
        const reason = document.getElementById('termReason').value;
        if (!reason) { toast('Please state a reason', 'error'); return; }
        try {
          await api('POST', `/api/contracts/${c.contract_id}/terminate`, { terminator_id: actorId, reason });
          closeModal();
          toast('Contract terminated', 'success');
          await selectContract(c.contract_id);
          renderContract();
        } catch(e) { toast('Terminate failed: ' + e.message, 'error'); }
      }}
    ]
  );
}

// ── MILESTONES ────────────────────────────────────────────────────────
function renderMilestones() {
  const el = document.getElementById('milestonesContent');
  const c = activeContract;
  if (!c) { el.innerHTML = `<div class="empty-state">No contract selected</div>`; return; }
  const milestones = (c.milestones||[]).sort((a,b)=>a.order-b.order);
  const records = c.milestone_records || [];

  const timelineItems = milestones.map((m, i) => {
    const rec = records.find(r => r.milestone_id === m.id) || {};
    const approved = rec.decision === 'approved';
    const submitted = rec.submitted && !approved;
    const isFirst = i === 0;
    const isLast = i === milestones.length - 1;
    const prevApproved = i === 0 || (records.find(r => r.milestone_id === milestones[i-1].id)||{}).decision === 'approved';

    let dotCls = '';
    let cardCls = '';
    if (approved) { dotCls = 'approved'; cardCls = 'approved-ms'; }
    else if (submitted) { dotCls = 'submitted'; }
    else if (prevApproved || isFirst) { dotCls = 'active'; cardCls = 'active-ms'; }

    const canSubmit = role === 'engineer' && !submitted && !approved && (isFirst || (records.find(r => r.milestone_id === milestones[i-1].id)||{}).decision === 'approved') && ['active','in_review'].includes(c.status);
    const canReview = role === 'client' && submitted && !approved && c.status === 'in_review';

    return `
      <div class="ms-row">
        <div class="ms-line">
          ${!isFirst ? `<div class="ms-connector"></div>` : '<div style="height:14px"></div>'}
          <div class="ms-dot ${dotCls}"></div>
          ${!isLast ? `<div class="ms-connector"></div>` : ''}
        </div>
        <div class="ms-card ${cardCls}" style="margin-left:10px;">
          <div class="ms-card-head">
            <div class="ms-card-title">${m.name}</div>
            <div style="display:flex;gap:8px;align-items:center;">
              <span class="amount amount-green">$${(m.payment_amount||0).toLocaleString('en-US',{minimumFractionDigits:2})}</span>
              ${statusBadge(approved?'approved':submitted?'in_review':dotCls==='active'?'active':'pending')}
            </div>
          </div>
          <div class="ms-card-desc">${m.description||''}</div>
          <div class="ms-card-meta">
            <span>Est. ${m.estimated_days||'?'} days</span>
            <span>${((m.payment_pct||0)*100).toFixed(0)}% of contract</span>
            <span>Max ${m.max_revisions||3} revisions</span>
            ${rec.cid ? `<span>CID: ${rec.cid.substring(0,16)}...</span>` : ''}
          </div>
          ${rec.decision === 'rejected' ? `<div class="contract-banner warning" style="margin-top:8px;">Rejected: ${rec.review_notes||'No notes'}</div>` : ''}
          ${rec.ipfs_cid && rec.decision !== 'approved' ? `<div style="margin-top:6px;font-size:10px;color:#f39c12;font-family:monospace;">[WATERMARKED PREVIEW] CID: <a href="/api/files/${rec.ipfs_cid}" target="_blank" style="color:#f39c12;">${rec.ipfs_cid.substring(0,20)}...</a></div>` : ''}
          ${rec.decision === 'approved' && rec.paid && !rec.final_cid && role === 'engineer' ? `<div class="contract-banner info" style="margin-top:8px;">Payment received - upload the final unwatermarked version.</div>` : ''}
          ${rec.final_cid ? `<div style="margin-top:6px;font-size:10px;color:#27ae60;font-family:monospace;">[FINAL] CID: <a href="/api/files/${rec.final_cid}" target="_blank" style="color:#27ae60;">${rec.final_cid.substring(0,20)}...</a></div>` : ''}
          <div style="display:flex;gap:8px;margin-top:10px;">
            ${canSubmit ? `<button class="btn btn-primary btn-sm" onclick="showSubmitDeliverable('${m.id}')">Submit Watermarked Preview</button>` : ''}
            ${canReview ? `
              <button class="btn btn-success btn-sm" onclick="reviewMilestone('${m.id}','approved')">Approve</button>
              <button class="btn btn-danger btn-sm" onclick="showRejectMilestone('${m.id}')">Request Revision</button>` : ''}
            ${rec.decision === 'approved' && rec.paid && !rec.final_cid && role === 'engineer' ? `<button class="btn btn-success btn-sm" onclick="showUploadFinal('${m.id}')">Upload Final Version</button>` : ''}
          </div>
        </div>
      </div>`;
  });

  el.innerHTML = `<div class="milestone-timeline">${timelineItems.join('')}</div>`;
}

function showSubmitDeliverable(milestoneId) {
  showModal('Submit Deliverable', `
    <div class="form-group">
      <label>File (Watermarked)</label>
      <div id="fileDropZone" style="border:2px dashed #bdc3c7;border-radius:4px;padding:28px 20px;text-align:center;cursor:pointer;background:#f8f9fa;"
        onclick="document.getElementById('subFileInput').click()"
        ondragover="event.preventDefault();this.style.borderColor='#3498db'"
        ondragleave="this.style.borderColor='#bdc3c7'"
        ondrop="handleFileDrop(event)">
        <div style="font-size:13px;font-weight:bold;color:#555;">Click to browse or drag and drop</div>
        <div style="font-size:11px;color:#7f8c8d;margin-top:4px;">DWG, PDF, IFC, DXF, ZIP, or any file</div>
      </div>
      <input id="subFileInput" type="file" style="display:none" onchange="handleFileSelect(this.files[0])">
      <div id="filePreview" style="display:none;margin-top:8px;padding:8px 12px;background:#d6eaf8;border:1px solid #a9cce3;border-radius:4px;display:flex;align-items:center;gap:8px;">
        <div style="flex:1;min-width:0;">
          <div id="fileName" style="font-family:monospace;font-size:11px;font-weight:bold;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"></div>
          <div id="fileSize" style="font-size:10px;color:#7f8c8d;margin-top:2px;"></div>
        </div>
        <button class="btn btn-ghost btn-sm" onclick="clearFileSelection()">Clear</button>
      </div>
    </div>
    <div class="form-group" style="margin-top:10px;">
      <label>Notes</label>
      <textarea id="subNotes" placeholder="Describe what is included in this submission..."></textarea>
    </div>`,
    [
      { label: 'Cancel', cls: 'btn-ghost', fn: closeModal },
      { label: 'Submit to IPFS + Blockchain', cls: 'btn-primary', fn: () => submitDeliverable(milestoneId) }
    ]
  );
}

let _selectedFile = null;

function handleFileSelect(file) {
  if (!file) return;
  _selectedFile = file;
  document.getElementById('fileDropZone').style.display = 'none';
  const prev = document.getElementById('filePreview');
  prev.style.display = 'flex';
  document.getElementById('fileName').textContent = file.name;
  document.getElementById('fileSize').textContent = formatBytes(file.size);
}

function handleFileDrop(event) {
  event.preventDefault();
  document.getElementById('fileDropZone').style.borderColor = '#bdc3c7';
  const file = event.dataTransfer.files[0];
  if (file) handleFileSelect(file);
}

function clearFileSelection() {
  _selectedFile = null;
  document.getElementById('subFileInput').value = '';
  document.getElementById('fileDropZone').style.display = 'block';
  document.getElementById('filePreview').style.display = 'none';
}

function formatBytes(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
}

async function submitDeliverable(milestoneId) {
  const c = activeContract;
  if (!_selectedFile) { toast('Please select a file first', 'error'); return; }
  const file = _selectedFile;
  try {
    const fd = new FormData();
    fd.append('file', file, file.name);
    fd.append('engineer_id', c.engineer);
    fd.append('contract_id', c.contract_id);
    fd.append('milestone_id', milestoneId);
    fd.append('engineer', c.engineer);
    fd.append('milestone', milestoneId);
    fd.append('notes', document.getElementById('subNotes').value || '');
    const r = await fetch(`${API}/api/submit`, { method: 'POST', body: fd });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || r.statusText);
    _selectedFile = null;
    closeModal();
    const cid = data.ipfs_cid || data.cid || '';
    toast(`Submitted! CID: ${cid.substring(0, 20)}...`, 'success');
    await selectContract(c.contract_id);
    renderMilestones();
  } catch(e) { toast('Submit failed: ' + e.message, 'error'); }
}

function showUploadFinal(milestoneId) {
  showModal('Upload Final Version', `
    <div class="contract-banner success" style="margin-bottom:12px;">Payment confirmed. Upload the unwatermarked final file.</div>
    <div class="form-group">
      <label>Final File</label>
      <div id="finalDropZone" style="border:2px dashed #bdc3c7;border-radius:4px;padding:28px 20px;text-align:center;cursor:pointer;background:#f8f9fa;"
        onclick="document.getElementById('finalFileInput').click()"
        ondragover="event.preventDefault();this.style.borderColor='#27ae60'"
        ondragleave="this.style.borderColor='#bdc3c7'"
        ondrop="handleFinalFileDrop(event)">
        <div style="font-size:13px;font-weight:bold;color:#555;">Click to browse or drag and drop</div>
        <div style="font-size:11px;color:#7f8c8d;margin-top:4px;">Upload the unwatermarked production file</div>
      </div>
      <input id="finalFileInput" type="file" style="display:none" onchange="handleFinalFileSelect(this.files[0])">
      <div id="finalFilePreview" style="display:none;margin-top:8px;padding:8px 12px;background:#d5f5e3;border:1px solid #a9dfbf;border-radius:4px;display:flex;align-items:center;gap:8px;">
        <div style="flex:1;min-width:0;">
          <div id="finalFileName" style="font-family:monospace;font-size:11px;font-weight:bold;"></div>
          <div id="finalFileSize" style="font-size:10px;color:#7f8c8d;margin-top:2px;"></div>
        </div>
        <button class="btn btn-ghost btn-sm" onclick="clearFinalFileSelection()">Clear</button>
      </div>
    </div>`,
    [
      { label: 'Cancel', cls: 'btn-ghost', fn: closeModal },
      { label: 'Upload Final Version', cls: 'btn-success', fn: () => submitFinal(milestoneId) }
    ]
  );
}

let _selectedFinalFile = null;

function handleFinalFileSelect(file) {
  if (!file) return;
  _selectedFinalFile = file;
  document.getElementById('finalDropZone').style.display = 'none';
  const prev = document.getElementById('finalFilePreview');
  prev.style.display = 'flex';
  document.getElementById('finalFileName').textContent = file.name;
  document.getElementById('finalFileSize').textContent = formatBytes(file.size);
}

function handleFinalFileDrop(event) {
  event.preventDefault();
  document.getElementById('finalDropZone').style.borderColor = '#bdc3c7';
  const file = event.dataTransfer.files[0];
  if (file) handleFinalFileSelect(file);
}

function clearFinalFileSelection() {
  _selectedFinalFile = null;
  document.getElementById('finalFileInput').value = '';
  document.getElementById('finalDropZone').style.display = 'block';
  document.getElementById('finalFilePreview').style.display = 'none';
}

async function submitFinal(milestoneId) {
  const c = activeContract;
  if (!_selectedFinalFile) { toast('Please select a file first', 'error'); return; }
  const file = _selectedFinalFile;
  try {
    const fd = new FormData();
    fd.append('file', file, file.name);
    fd.append('engineer_id', c.engineer);
    fd.append('engineer', c.engineer);
    const r = await fetch(`${API}/api/contracts/${c.contract_id}/milestones/${milestoneId}/final`, { method: 'POST', body: fd });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || r.statusText);
    _selectedFinalFile = null;
    closeModal();
    toast(`Final version uploaded. CID: ${(data.final_cid||'').substring(0,20)}...`, 'success');
    await selectContract(c.contract_id);
    renderMilestones();
  } catch(e) { toast('Upload failed: ' + e.message, 'error'); }
}

async function reviewMilestone(milestoneId, decision) {
  const c = activeContract;
  try {
    await api('POST', `/api/contracts/${c.contract_id}/review`, {
      client_id: c.client, milestone: milestoneId, decision, notes: '',
    });
    toast(`Milestone ${decision}!`, decision === 'approved' ? 'success' : 'error');
    await selectContract(c.contract_id);
    renderMilestones();
  } catch(e) { toast('Review failed: ' + e.message, 'error'); }
}

function showRejectMilestone(milestoneId) {
  showModal('Request Revision', `
    <div class="form-group"><label>Revision Notes</label><textarea id="rejNotes" placeholder="Describe what needs to be changed..."></textarea></div>`,
    [
      { label: 'Cancel', cls: 'btn-ghost', fn: closeModal },
      { label: 'Request Revision', cls: 'btn-danger', fn: async () => {
        const notes = document.getElementById('rejNotes').value;
        const c = activeContract;
        try {
          await api('POST', `/api/contracts/${c.contract_id}/review`, {
            client_id: c.client, milestone: milestoneId, decision: 'rejected', notes,
          });
          closeModal();
          toast('Revision requested', 'success');
          await selectContract(c.contract_id);
          renderMilestones();
        } catch(e) { toast('Review failed: ' + e.message, 'error'); }
      }}
    ]
  );
}

// ── DELIVERABLES ──────────────────────────────────────────────────────
function renderDeliverables() {
  const el = document.getElementById('deliverablesContent');
  const c = activeContract;
  if (!c) { el.innerHTML = `<div class="empty-state">No contract selected</div>`; return; }
  const records = (c.milestone_records||[]).filter(r => r.cid || r.ipfs_cid);
  if (records.length === 0) { el.innerHTML = `<div class="panel"><div class="empty-state">No deliverables submitted yet</div></div>`; return; }

  el.innerHTML = `
    <div class="panel">
      <div class="panel-head"><h3>Submitted Deliverables</h3></div>
      <div class="panel-body" style="padding:0;">
        <table>
          <thead><tr><th>Milestone</th><th>Watermarked Preview</th><th>Final Version</th><th>Submitted</th><th>Decision</th></tr></thead>
          <tbody>
            ${records.map(r => {
              const def = (c.milestones||[]).find(m => m.id === r.milestone_id) || {};
              return `<tr>
                <td>${def.name||r.milestone_id}</td>
                <td class="hash" style="color:#f39c12;"><a href="/api/files/${r.ipfs_cid||r.cid||''}" target="_blank" style="color:#f39c12;">${(r.ipfs_cid||r.cid||'').substring(0,24)}...</a> <span class="badge badge-amber" style="font-size:9px;">WATERMARKED</span></td>
                <td class="hash" style="color:#27ae60;">${r.final_cid ? `<a href="/api/files/${r.final_cid}" target="_blank" style="color:#27ae60;">${r.final_cid.substring(0,24)}...</a> <span class="badge badge-green" style="font-size:9px;">FINAL</span>` : '<span style="color:#7f8c8d;">Pending payment</span>'}</td>
                <td class="mono" style="color:#7f8c8d;">${r.submitted_at ? timeAgo(r.submitted_at) : '—'}</td>
                <td>${statusBadge(r.decision||'pending')}</td>
              </tr>`;
            }).join('')}
          </tbody>
        </table>
      </div>
    </div>`;
}

// ── INVOICES ──────────────────────────────────────────────────────────
async function renderInvoices() {
  const el = document.getElementById('invoicesContent');
  const c = activeContract;
  if (!c) { el.innerHTML = `<div class="empty-state">No contract selected</div>`; return; }
  try {
    const data = await api('GET', `/api/contracts/${c.contract_id}/invoices`);
    const invoices = data.invoices || [];
    if (invoices.length === 0) {
      el.innerHTML = `<div class="panel"><div class="empty-state">No invoices yet. Invoices are auto-generated when milestones are approved.</div></div>`;
      return;
    }
    const now = Date.now() / 1000;
    el.innerHTML = `
      <div class="panel">
        <div class="panel-head"><h3>Invoices</h3></div>
        <div class="panel-body" style="padding:0;">
          <table>
            <thead><tr><th>Invoice</th><th>Milestone</th><th>Amount</th><th>Issued</th><th>Due</th><th>Late Fee</th><th>Status</th><th></th></tr></thead>
            <tbody>
              ${invoices.map(inv => {
                const overdue = inv.status !== 'paid' && inv.due_date < now;
                const daysLeft = Math.ceil((inv.due_date - now) / 86400);
                const def = (c.milestones||[]).find(m => m.id === inv.milestone_id) || {};
                return `<tr class="${overdue?'inv-overdue':''}">
                  <td class="hash">${(inv.invoice_id||'').substring(0,12)}...
                  <td>${def.name||inv.milestone_id}</td>
                  <td class="amount amount-green">$${(inv.amount||0).toLocaleString('en-US',{minimumFractionDigits:2})}</td>
                  <td class="mono" style="color:#7f8c8d;">${timeAgo(inv.issued_at)}</td>
                  <td>${overdue?'OVERDUE ':''} ${daysLeft > 0 ? daysLeft+'d left' : Math.abs(daysLeft)+'d overdue'}</td>
                  <td class="amount-red">${inv.late_fee_accrued ? '$'+inv.late_fee_accrued.toLocaleString('en-US',{minimumFractionDigits:2}) : '—'}</td>
                  <td>${statusBadge(inv.status||'pending')}</td>
                  <td>${inv.status !== 'paid' && role === 'client' ? `<button class="btn btn-success btn-sm" onclick="payInvoice('${inv.invoice_id}','${inv.milestone_id}')">Pay Now</button>` : ''}</td>
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>
      </div>`;
  } catch(e) {
    el.innerHTML = `<div class="empty-state" style="color:#e74c3c">Error loading invoices: ${e.message}</div>`;
  }
}

async function payInvoice(invoiceId, milestoneId) {
  const c = activeContract;
  if (!confirm('Release payment for this milestone?')) return;
  try {
    await api('POST', `/api/contracts/${c.contract_id}/milestones/${milestoneId}/release`, {
      client_id: c.client, invoice_id: invoiceId,
    });
    toast('Payment released!', 'success');
    await selectContract(c.contract_id);
    renderInvoices();
  } catch(e) { toast('Payment failed: ' + e.message, 'error'); }
}

// ── CHANGE ORDERS ─────────────────────────────────────────────────────
async function renderChangeOrders() {
  const el = document.getElementById('changeOrdersContent');
  const c = activeContract;
  if (!c) { el.innerHTML = `<div class="empty-state">No contract selected</div>`; return; }
  try {
    const data = await api('GET', `/api/contracts/${c.contract_id}/change-orders`);
    const orders = data.change_orders || [];
    const actorId = role === 'engineer' ? c.engineer : c.client;

    const proposeBtn = (c.status === 'active' || c.status === 'in_review') ?
      `<button class="btn btn-primary btn-sm" onclick="showProposeChangeOrder()">+ Propose Change</button>` : '';

    let ordersHtml = orders.length === 0 ? `<div class="empty-state">No change orders yet</div>` :
      orders.map(co => {
        const isPending = co.status === 'pending';
        const canRespond = isPending && co.proposed_by !== actorId;
        const canWithdraw = isPending && co.proposed_by === actorId;
        const statusCls = isPending?'pending':co.status==='approved'?'approved':'rejected';
        return `
          <div class="co-card ${statusCls}">
            <div class="co-card-head">
              <div>
                <div style="font-weight:bold;font-size:13px;">${co.title||'Change Order'}</div>
                <div style="color:#7f8c8d;font-size:11px;">By: ${co.proposed_by?.substring(0,20)||'?'}... &middot; ${timeAgo(co.proposed_at)}</div>
              </div>
              <div style="display:flex;gap:8px;align-items:center;">
                <span class="amount amount-amber">+$${(co.cost_delta||0).toLocaleString('en-US',{minimumFractionDigits:2})}</span>
                ${statusBadge(co.status||'pending')}
              </div>
            </div>
            <div style="font-size:12px;color:#7f8c8d;margin-bottom:6px;">${co.description||''}</div>
            <div style="display:flex;gap:14px;font-size:10px;color:#7f8c8d;font-family:monospace;">
              <span>Days added: ${co.days_delta||0}</span>
              ${co.responded_at ? `<span>Responded: ${timeAgo(co.responded_at)}</span>` : ''}
            </div>
            ${canRespond || canWithdraw ? `
              <div class="co-actions">
                ${canRespond ? `
                  <button class="btn btn-success btn-sm" onclick="respondCO('${co.change_order_id}','approved')">Approve</button>
                  <button class="btn btn-danger btn-sm" onclick="showRejectCO('${co.change_order_id}')">Reject</button>` : ''}
                ${canWithdraw ? `<button class="btn btn-ghost btn-sm" onclick="withdrawCO('${co.change_order_id}')">Withdraw</button>` : ''}
              </div>` : ''}
          </div>`;
      }).join('');

    el.innerHTML = `
      <div style="display:flex;justify-content:flex-end;margin-bottom:14px;">${proposeBtn}</div>
      ${ordersHtml}`;
  } catch(e) {
    el.innerHTML = `<div class="empty-state" style="color:#e74c3c">Error: ${e.message}</div>`;
  }
}

function showProposeChangeOrder() {
  const c = activeContract;
  const actorId = role === 'engineer' ? c.engineer : c.client;
  showModal('Propose Change Order', `
    <div class="form-group"><label>Title</label><input id="co_title" placeholder="Additional structural analysis"></div>
    <div class="form-group" style="margin-top:10px;"><label>Description</label><textarea id="co_desc" placeholder="Detailed scope of the change..."></textarea></div>
    <div class="form-row cols-2" style="margin-top:10px;">
      <div class="form-group"><label>Additional Cost ($)</label><input id="co_cost" type="number" step="100" value="0"></div>
      <div class="form-group"><label>Additional Days</label><input id="co_days" type="number" value="0"></div>
    </div>`,
    [
      { label: 'Cancel', cls: 'btn-ghost', fn: closeModal },
      { label: 'Submit Change Order', cls: 'btn-primary', fn: async () => {
        try {
          await api('POST', `/api/contracts/${c.contract_id}/change-orders`, {
            proposer_id: actorId,
            title: document.getElementById('co_title').value,
            description: document.getElementById('co_desc').value,
            cost_delta: parseFloat(document.getElementById('co_cost').value)||0,
            days_delta: parseInt(document.getElementById('co_days').value)||0,
          });
          closeModal();
          toast('Change order submitted', 'success');
          renderChangeOrders();
        } catch(e) { toast('Failed: ' + e.message, 'error'); }
      }}
    ]
  );
}

async function respondCO(orderId, decision) {
  const c = activeContract;
  const actorId = role === 'engineer' ? c.engineer : c.client;
  try {
    await api('POST', `/api/contracts/${c.contract_id}/change-orders/${orderId}/respond`, {
      responder_id: actorId, decision, notes: '',
    });
    toast(`Change order ${decision}`, decision === 'approved' ? 'success' : 'error');
    await selectContract(c.contract_id);
    renderChangeOrders();
  } catch(e) { toast('Failed: ' + e.message, 'error'); }
}

function showRejectCO(orderId) {
  showModal('Reject Change Order', `
    <div class="form-group"><label>Reason</label><textarea id="coRejNotes" placeholder="Explain why the change is rejected..."></textarea></div>`,
    [
      { label: 'Cancel', cls: 'btn-ghost', fn: closeModal },
      { label: 'Reject', cls: 'btn-danger', fn: async () => {
        const c = activeContract;
        const actorId = role === 'engineer' ? c.engineer : c.client;
        try {
          await api('POST', `/api/contracts/${c.contract_id}/change-orders/${orderId}/respond`, {
            responder_id: actorId, decision: 'rejected', notes: document.getElementById('coRejNotes').value,
          });
          closeModal();
          toast('Change order rejected', 'success');
          renderChangeOrders();
        } catch(e) { toast('Failed: ' + e.message, 'error'); }
      }}
    ]
  );
}

async function withdrawCO(orderId) {
  const c = activeContract;
  const actorId = role === 'engineer' ? c.engineer : c.client;
  if (!confirm('Withdraw this change order?')) return;
  try {
    await api('POST', `/api/contracts/${c.contract_id}/change-orders/${orderId}/withdraw`, { requester_id: actorId });
    toast('Change order withdrawn', 'success');
    renderChangeOrders();
  } catch(e) { toast('Failed: ' + e.message, 'error'); }
}

// ── PAYMENTS ──────────────────────────────────────────────────────────
async function renderPayments() {
  const el = document.getElementById('paymentsContent');
  const c = activeContract;
  try {
    const walletsData = await api('GET', '/api/wallets');
    wallets = walletsData.wallets || [];

    let contractSection = '';
    if (c) {
      const st = c.status;
      const downAmt = (c.terms?.down_payment_pct||0) * c.total_value;
      const needsDown = st === 'pending_down_payment' && role === 'client';

      contractSection = `
        <div class="panel" style="margin-bottom:14px;">
          <div class="panel-head"><h3>Contract Payments - ${c.project_name}</h3></div>
          <div class="panel-body">
            <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;margin-bottom:14px;">
              <div style="text-align:center;padding:10px;background:#f8f9fa;border:1px solid #bdc3c7;border-radius:4px;">
                <div style="font-size:10px;font-weight:bold;color:#7f8c8d;margin-bottom:4px;">DOWN PAYMENT</div>
                <div style="font-size:18px;font-weight:bold;color:${c.down_payment_paid?'#27ae60':'#f39c12'};">$${downAmt.toLocaleString('en-US',{minimumFractionDigits:2})}</div>
                ${c.down_payment_paid ? `<span class="badge badge-green" style="margin-top:4px;">Paid</span>` : `<span class="badge badge-amber" style="margin-top:4px;">Pending</span>`}
              </div>
              <div style="text-align:center;padding:10px;background:#f8f9fa;border:1px solid #bdc3c7;border-radius:4px;">
                <div style="font-size:10px;font-weight:bold;color:#7f8c8d;margin-bottom:4px;">IN ESCROW</div>
                <div style="font-size:18px;font-weight:bold;color:#3498db;">$${((c.escrow_balance||0)).toLocaleString('en-US',{minimumFractionDigits:2})}</div>
              </div>
              <div style="text-align:center;padding:10px;background:#f8f9fa;border:1px solid #bdc3c7;border-radius:4px;">
                <div style="font-size:10px;font-weight:bold;color:#7f8c8d;margin-bottom:4px;">TOTAL PAID</div>
                <div style="font-size:18px;font-weight:bold;color:#27ae60;">$${getTotalPaid(c).toLocaleString('en-US',{minimumFractionDigits:2})}</div>
              </div>
            </div>
            ${needsDown ? `
              <div class="contract-banner warning">Down payment of $${downAmt.toLocaleString('en-US',{minimumFractionDigits:2})} required to activate contract.</div>
              <button class="btn btn-primary" style="margin-top:8px;" onclick="payDownPayment()">Pay Down Payment ($${downAmt.toLocaleString('en-US',{minimumFractionDigits:2})})</button>
            ` : ''}
          </div>
        </div>`;
    }

    el.innerHTML = contractSection + `
      <div class="panel">
        <div class="panel-head"><h3>Wallets</h3></div>
        <div class="panel-body">
          ${wallets.map(w => `
            <div class="wallet-card">
              <div class="wallet-card-head">
                <div>
                  <div style="font-size:11px;color:#7f8c8d;font-family:monospace;">${w.wallet_type?.toUpperCase()||'WALLET'} - ${w.owner?.substring(0,20)||'?'}...</div>
                  <div class="wallet-balance-big">$${(w.balance||0).toLocaleString('en-US',{minimumFractionDigits:2})}</div>
                  <div class="wallet-sub">Available: $${((w.balance||0)-(w.locked_balance||0)).toLocaleString('en-US',{minimumFractionDigits:2})} / Locked: $${(w.locked_balance||0).toLocaleString('en-US',{minimumFractionDigits:2})}</div>
                </div>
                <div class="badge ${w.wallet_type==='escrow'?'badge-purple':w.wallet_type==='engineer'?'badge-blue':'badge-green'}">${w.wallet_type}</div>
              </div>
              <div class="wallet-row"><span style="color:#7f8c8d;">Wallet ID</span><span class="hash">${(w.wallet_id||'').substring(0,24)}...</span></div>
              <div class="wallet-row"><span style="color:#7f8c8d;">Transactions</span><span class="mono">${w.transactions?.length||0}</span></div>
            </div>`).join('')}
        </div>
      </div>`;
  } catch(e) {
    el.innerHTML = `<div class="empty-state" style="color:#e74c3c">Error: ${e.message}</div>`;
  }
}

function getTotalPaid(c) {
  const ms = (c.milestone_records||[]).reduce((s,r) => s + (r.paid ? (r.payment_released||0) : 0), 0);
  return ms + (c.down_payment_paid || 0);
}

async function payDownPayment() {
  const c = activeContract;
  if (!confirm('Confirm down payment?')) return;
  try {
    await api('POST', `/api/contracts/${c.contract_id}/down-payment`, { client_id: c.client });
    toast('Down payment sent! Contract is now active.', 'success');
    await selectContract(c.contract_id);
    updateLockIcons();
    renderPayments();
  } catch(e) { toast('Payment failed: ' + e.message, 'error'); }
}

// ── BLOCKCHAIN EXPLORER ────────────────────────────────────────────────
async function renderBlockchain() {
  const el = document.getElementById('blockchainContent');
  try {
    const [chainData, txData] = await Promise.all([
      api('GET', '/api/blockchain'),
      api('GET', '/api/blockchain/transactions?limit=50'),
    ]);
    const blocks = chainData.blocks || [];
    const txs = txData.transactions || [];

    el.innerHTML = `
      <div class="grid-2">
        <div class="panel">
          <div class="panel-head"><h3>Transactions</h3><span class="badge badge-blue">${txs.length}</span></div>
          <div style="max-height:500px;overflow-y:auto;">
            <table>
              <thead><tr><th>Type</th><th>Contract</th><th>Time</th></tr></thead>
              <tbody>
                ${txs.map(tx => `
                  <tr>
                    <td><span class="badge badge-blue">${tx.tx_type}</span></td>
                    <td class="hash">${(tx.contract_id||'').substring(0,12)}...</td>
                    <td class="mono" style="color:#7f8c8d;">${timeAgo(tx.timestamp)}</td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div>
        <div class="panel">
          <div class="panel-head"><h3>Blocks</h3><span class="badge badge-green">${blocks.length}</span></div>
          <div style="max-height:500px;overflow-y:auto;">
            ${blocks.slice().reverse().map(b => `
              <div style="padding:8px 12px;border-bottom:1px solid #ecf0f1;">
                <div style="display:flex;justify-content:space-between;margin-bottom:2px;">
                  <span class="badge badge-gray">#${b.index}</span>
                  <span class="hash">${timeAgo(b.timestamp)}</span>
                </div>
                <div class="hash">Hash: ${(b.block_hash||b.hash||'').substring(0,32)}...</div>
                <div class="hash">Prev: ${(b.previous_hash||'').substring(0,32)}...</div>
                <div style="font-size:10px;color:#7f8c8d;margin-top:2px;font-family:monospace;">Nonce: ${b.nonce||0} / Txs: ${b.transactions?.length||0}</div>
              </div>`).join('')}
          </div>
        </div>
      </div>`;
  } catch(e) {
    el.innerHTML = `<div class="empty-state" style="color:#e74c3c">Error: ${e.message}</div>`;
  }
}

// ── NEW CONTRACT WIZARD ────────────────────────────────────────────────
function renderNewContractWizard() {
  wizardStep = 0;
  wizardData = { milestones: [] };
  renderWizardStep();
}

function renderWizardStep() {
  const el = document.getElementById('wizardContent');
  const steps = ['Parties & Project', 'Contract Terms', 'Milestones', 'Review & Create'];
  const stepsHtml = steps.map((s,i) => `
    <div class="wz-step">
      <div class="wz-num ${i < wizardStep ? 'done' : i === wizardStep ? 'active' : ''}">${i < wizardStep ? 'done' : i+1}</div>
      <div class="wz-label ${i === wizardStep ? 'active' : ''}">${s}</div>
    </div>
    ${i < steps.length-1 ? '<div class="wz-divider"></div>' : ''}`).join('');

  let bodyHtml = '';
  if (wizardStep === 0) {
    bodyHtml = `
      <div class="panel">
        <div class="panel-head"><h3>Project Information</h3></div>
        <div class="panel-body">
          <div class="form-row">
            <div class="form-group"><label>Project Name</label><input id="wz_name" value="${wizardData.project_name||''}" placeholder="Highway Bridge Structural Design"></div>
          </div>
          <div class="form-row cols-2">
            <div class="form-group"><label>Engineer ID (auto-generated if blank)</label><input id="wz_eng" value="${wizardData.engineer_id||''}" placeholder="Leave blank to auto-generate"></div>
            <div class="form-group"><label>Client ID (auto-generated if blank)</label><input id="wz_cli" value="${wizardData.client_id||''}" placeholder="Leave blank to auto-generate"></div>
          </div>
          <div class="form-row">
            <div class="form-group"><label>Total Contract Value ($)</label><input id="wz_val" type="number" step="1000" value="${wizardData.total_value||50000}"></div>
          </div>
        </div>
      </div>`;
  } else if (wizardStep === 1) {
    const t = wizardData.terms || {};
    bodyHtml = `
      <div class="panel">
        <div class="panel-head"><h3>Contract Terms</h3></div>
        <div class="panel-body">
          <div class="form-row">
            <div class="form-group"><label>Scope of Work</label><textarea id="wz_scope" placeholder="Full structural analysis, foundation design...">${t.scope||''}</textarea></div>
          </div>
          <div class="form-row cols-2">
            <div class="form-group"><label>Governing Law</label><input id="wz_law" value="${t.governing_law||'State of California'}"></div>
            <div class="form-group"><label>IP Ownership</label>
              <select id="wz_ip">
                <option value="client" ${t.ip_ownership==='client'?'selected':''}>Client</option>
                <option value="engineer" ${t.ip_ownership==='engineer'?'selected':''}>Engineer</option>
                <option value="joint" ${t.ip_ownership==='joint'?'selected':''}>Joint</option>
              </select>
            </div>
          </div>
          <div class="form-row cols-3">
            <div class="form-group"><label>Down Payment %</label><input id="wz_down" type="number" min="0" max="50" step="5" value="${((t.down_payment_pct||0.2)*100).toFixed(0)}"></div>
            <div class="form-group"><label>Payment Due (days)</label><input id="wz_pdue" type="number" value="${t.payment_due_days||30}"></div>
            <div class="form-group"><label>Late Fee %/day</label><input id="wz_late" type="number" step="0.01" value="${((t.late_fee_pct_per_day||0.005)*100).toFixed(2)}"></div>
          </div>
          <div class="form-row cols-3">
            <div class="form-group"><label>Warranty (days)</label><input id="wz_war" type="number" value="${t.warranty_period_days||90}"></div>
            <div class="form-group"><label>Revision Limit</label><input id="wz_rev" type="number" value="${t.revision_limit||3}"></div>
            <div class="form-group"><label>Termination Fee %</label><input id="wz_term" type="number" step="5" value="${((t.termination_fee_pct||0.1)*100).toFixed(0)}"></div>
          </div>
          <div class="form-row cols-2">
            <div class="form-group"><label>Notice Period (days)</label><input id="wz_notice" type="number" value="${t.notice_period_days||14}"></div>
          </div>
        </div>
      </div>`;
  } else if (wizardStep === 2) {
    const totalVal = wizardData.total_value || 50000;
    const downPct = (wizardData.terms?.down_payment_pct || 0.2);
    const remaining = totalVal * (1 - downPct);
    const msTotal = wizardData.milestones.reduce((s,m) => s + (m.payment_amount||0), 0);
    const msLeft = remaining - msTotal;

    bodyHtml = `
      <div class="panel">
        <div class="panel-head">
          <h3>Milestone Definitions</h3>
          <div style="display:flex;gap:8px;align-items:center;">
            <span style="font-size:11px;color:#7f8c8d;">Remaining: <span style="color:${Math.abs(msLeft)<1?'#27ae60':'#f39c12'};font-weight:bold;">$${msLeft.toLocaleString('en-US',{minimumFractionDigits:2})}</span></span>
            <button class="btn btn-ghost btn-sm" onclick="addMilestone()">+ Add Milestone</button>
          </div>
        </div>
        <div class="panel-body" id="msBuilderList">
          ${wizardData.milestones.length === 0 ? `<div class="empty-state">No milestones yet. Add at least one.</div>` :
            wizardData.milestones.map((m, i) => renderMilestoneBuilderRow(m, i)).join('')}
        </div>
      </div>
      <div class="contract-banner ${Math.abs(msLeft)<1?'success':'warning'}" style="font-size:11px;">
        Milestone total: $${msTotal.toLocaleString('en-US',{minimumFractionDigits:2})} / $${remaining.toLocaleString('en-US',{minimumFractionDigits:2})}
        ${Math.abs(msLeft) >= 1 ? ` - $${Math.abs(msLeft).toLocaleString('en-US',{minimumFractionDigits:2})} ${msLeft>0?'remaining':'over'}` : ' - Balanced'}
      </div>`;
  } else if (wizardStep === 3) {
    const t = wizardData.terms || {};
    bodyHtml = `
      <div class="grid-2">
        <div class="panel">
          <div class="panel-head"><h3>Summary</h3></div>
          <div class="panel-body">
            <div class="wallet-row"><span style="color:#7f8c8d;">Project</span><span>${wizardData.project_name}</span></div>
            <div class="wallet-row"><span style="color:#7f8c8d;">Total Value</span><span class="amount amount-green">$${(wizardData.total_value||0).toLocaleString('en-US',{minimumFractionDigits:2})}</span></div>
            <div class="wallet-row"><span style="color:#7f8c8d;">Down Payment</span><span class="amount amount-amber">${((t.down_payment_pct||0.2)*100).toFixed(0)}%</span></div>
            <div class="wallet-row"><span style="color:#7f8c8d;">Milestones</span><span>${wizardData.milestones.length}</span></div>
            <div class="wallet-row"><span style="color:#7f8c8d;">Governing Law</span><span>${t.governing_law||'—'}</span></div>
            <div class="wallet-row"><span style="color:#7f8c8d;">IP Ownership</span><span>${t.ip_ownership||'—'}</span></div>
          </div>
        </div>
        <div class="panel">
          <div class="panel-head"><h3>Milestones</h3></div>
          <div class="panel-body" style="padding:0;">
            <table>
              <thead><tr><th>#</th><th>Name</th><th>Amount</th><th>Days</th></tr></thead>
              <tbody>
                ${wizardData.milestones.map((m,i) => `
                  <tr>
                    <td class="mono">${i+1}</td>
                    <td>${m.name}</td>
                    <td class="amount amount-green">$${(m.payment_amount||0).toLocaleString('en-US',{minimumFractionDigits:2})}</td>
                    <td class="mono">${m.estimated_days||'—'}</td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      <div class="contract-banner info">After creation, the contract enters DRAFT status. The engineer must sign first, then the client.</div>`;
  }

  const prevBtn = wizardStep > 0 ? `<button class="btn btn-ghost" onclick="wizardPrev()">Back</button>` : '';
  const nextBtn = wizardStep < 3 ?
    `<button class="btn btn-primary" onclick="wizardNext()">Next</button>` :
    `<button class="btn btn-success" onclick="createContract()">Create Contract</button>`;

  el.innerHTML = `
    <div class="wizard-steps">${stepsHtml}</div>
    ${bodyHtml}
    <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;">
      ${prevBtn}
      ${nextBtn}
    </div>`;
}

function renderMilestoneBuilderRow(m, i) {
  return `
    <div style="background:#f8f9fa;border:1px solid #bdc3c7;border-radius:4px;padding:10px;margin-bottom:8px;">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <span style="font-size:11px;font-weight:bold;color:#3498db;">Milestone ${i+1}</span>
        <button class="btn btn-ghost btn-sm" onclick="removeMilestone(${i})">Remove</button>
      </div>
      <div class="form-row cols-2">
        <div class="form-group"><label>Name</label><input value="${m.name||''}" oninput="wizardData.milestones[${i}].name=this.value"></div>
        <div class="form-group"><label>Amount ($)</label><input type="number" step="100" value="${m.payment_amount||0}" oninput="wizardData.milestones[${i}].payment_amount=parseFloat(this.value)||0;refreshMsTotal()"></div>
      </div>
      <div class="form-row">
        <div class="form-group"><label>Description</label><input value="${m.description||''}" placeholder="What deliverables are included..." oninput="wizardData.milestones[${i}].description=this.value"></div>
      </div>
      <div class="form-row cols-2">
        <div class="form-group"><label>Est. Days</label><input type="number" value="${m.estimated_days||30}" oninput="wizardData.milestones[${i}].estimated_days=parseInt(this.value)||30"></div>
        <div class="form-group"><label>Max Revisions</label><input type="number" value="${m.max_revisions||3}" oninput="wizardData.milestones[${i}].max_revisions=parseInt(this.value)||3"></div>
      </div>
    </div>`;
}

function addMilestone() {
  wizardData.milestones.push({ name: '', description: '', payment_amount: 0, estimated_days: 30, max_revisions: 3 });
  renderWizardStep();
}

function removeMilestone(i) {
  wizardData.milestones.splice(i, 1);
  renderWizardStep();
}

function refreshMsTotal() {
  renderWizardStep();
}

function wizardNext() {
  if (wizardStep === 0) {
    wizardData.project_name = document.getElementById('wz_name').value;
    wizardData.engineer_id = document.getElementById('wz_eng').value || null;
    wizardData.client_id = document.getElementById('wz_cli').value || null;
    wizardData.total_value = parseFloat(document.getElementById('wz_val').value) || 50000;
    if (!wizardData.project_name) { toast('Enter a project name', 'error'); return; }
  } else if (wizardStep === 1) {
    wizardData.terms = {
      scope: document.getElementById('wz_scope').value,
      governing_law: document.getElementById('wz_law').value || 'State of California',
      ip_ownership: document.getElementById('wz_ip').value,
      down_payment_pct: parseFloat(document.getElementById('wz_down').value) / 100,
      payment_due_days: parseInt(document.getElementById('wz_pdue').value) || 30,
      late_fee_pct_per_day: parseFloat(document.getElementById('wz_late').value) / 100,
      warranty_period_days: parseInt(document.getElementById('wz_war').value) || 90,
      revision_limit: parseInt(document.getElementById('wz_rev').value) || 3,
      termination_fee_pct: parseFloat(document.getElementById('wz_term').value) / 100,
      notice_period_days: parseInt(document.getElementById('wz_notice').value) || 14,
    };
  } else if (wizardStep === 2) {
    if (wizardData.milestones.length === 0) { toast('Add at least one milestone', 'error'); return; }
    if (wizardData.milestones.some(m => !m.name)) { toast('All milestones need a name', 'error'); return; }
    const totalVal = wizardData.total_value || 50000;
    const downPct = wizardData.terms?.down_payment_pct || 0.2;
    const remaining = totalVal * (1 - downPct);
    const msTotal = wizardData.milestones.reduce((s,m) => s + (m.payment_amount||0), 0);
    if (Math.abs(msTotal - remaining) >= 1) {
      toast(`Milestone total ($${msTotal.toFixed(2)}) must equal remaining value ($${remaining.toFixed(2)})`, 'error');
      return;
    }
  }
  wizardStep++;
  renderWizardStep();
}

function wizardPrev() {
  wizardStep--;
  renderWizardStep();
}

async function createContract() {
  const totalVal = wizardData.total_value || 50000;
  const downPct = wizardData.terms?.down_payment_pct || 0.2;
  const milestones = wizardData.milestones.map((m, i) => ({
    ...m,
    id: `ms_${i+1}`,
    order: i,
    payment_pct: (m.payment_amount || 0) / totalVal,
  }));
  const body = {
    project_name: wizardData.project_name,
    total_value: totalVal,
    terms: wizardData.terms,
    milestones,
  };
  if (wizardData.engineer_id) body.engineer_id = wizardData.engineer_id;
  if (wizardData.client_id) body.client_id = wizardData.client_id;

  try {
    const data = await api('POST', '/api/contracts', body);
    toast('Contract created! Check Contract page to sign.', 'success');
    await loadAll();
    await selectContract(data.contract_id || data.contract?.contract_id);
    navigate('contract');
  } catch(e) { toast('Create failed: ' + e.message, 'error'); }
}

// ── Helpers ─────────────────────────────────────────────────────────────
function statusBadge(status) {
  const map = {
    draft:                      ['badge-gray',   'DRAFT'],
    pending_client_signature:   ['badge-amber',  'PENDING CLIENT SIG'],
    pending_engineer_signature: ['badge-amber',  'PENDING ENG SIG'],
    pending_down_payment:       ['badge-amber',  'PENDING PAYMENT'],
    active:                     ['badge-green',  'ACTIVE'],
    in_review:                  ['badge-blue',   'IN REVIEW'],
    completed:                  ['badge-green',  'COMPLETED'],
    terminated:                 ['badge-red',    'TERMINATED'],
    pending:                    ['badge-gray',   'PENDING'],
    submitted:                  ['badge-blue',   'SUBMITTED'],
    approved:                   ['badge-green',  'APPROVED'],
    rejected:                   ['badge-red',    'REJECTED'],
    paid:                       ['badge-green',  'PAID'],
    overdue:                    ['badge-red',    'OVERDUE'],
  };
  const [cls, label] = map[status] || ['badge-gray', status?.toUpperCase() || '—'];
  return `<span class="badge ${cls}">${label}</span>`;
}

function timeAgo(ts) {
  if (!ts) return '—';
  const d = ts > 1e10 ? ts : ts * 1000;
  const diff = Date.now() - d;
  if (diff < 60000) return 'just now';
  if (diff < 3600000) return Math.floor(diff/60000) + 'm ago';
  if (diff < 86400000) return Math.floor(diff/3600000) + 'h ago';
  return Math.floor(diff/86400000) + 'd ago';
}

function getCurrentMilestone(c) {
  const records = c.milestone_records || [];
  const milestones = (c.milestones || []).sort((a,b)=>a.order-b.order);
  for (const m of milestones) {
    const rec = records.find(r => r.milestone_id === m.id);
    if (!rec || !(rec.decision === 'approved' && rec.paid)) return rec || { milestone_id: m.id };
  }
  return null;
}

function renderContractBanner(containerId, c) {
  const el = document.getElementById(containerId);
  if (!c) { el.innerHTML = ''; return; }
  const st = c.status;
  let type = 'info', msg = '';
  if (st === 'draft') { type='warning'; msg=`Contract in DRAFT - engineer must sign first.`; }
  else if (st === 'pending_client_signature') { type='warning'; msg=`Awaiting client signature to proceed.`; }
  else if (st === 'pending_engineer_signature') { type='warning'; msg=`Client counter-proposed - awaiting engineer review.`; }
  else if (st === 'pending_down_payment') { type='warning'; msg=`Both parties signed. Client must pay down payment of $${((c.terms?.down_payment_pct||0)*c.total_value).toLocaleString('en-US',{minimumFractionDigits:2})} to activate.`; }
  else if (st === 'active') { type='success'; msg=`Contract active - ${c.project_name}`; }
  else if (st === 'in_review') { type='info'; msg=`Milestone under client review.`; }
  else if (st === 'completed') { type='success'; msg=`Project completed!`; }
  else if (st === 'terminated') { type='danger'; msg=`Contract terminated.`; }
  el.innerHTML = msg ? `<div class="contract-banner ${type}">${msg}</div>` : '';
}

// ── Init ───────────────────────────────────────────────────────────────
loadAll();
setInterval(loadAll, 30000);
