import {escapeHtml as esc, localTime} from './common.js';

const runInput = document.querySelector('#s02-run-id');
const roleSelect = document.querySelector('#s02-role');
const refreshBtn = document.querySelector('#s02-refresh');
const errorBanner = document.querySelector('#s02-error');
const statusBanner = document.querySelector('#s02-status');
const machinesGrid = document.querySelector('#s02-machines');
const eventsBody = document.querySelector('#s02-events-rows');

async function s02Fetch(path, options = {}) {
  const headers = {'X-S02-Role': roleSelect?.value || 'viewer', ...(options.headers || {})};
  const response = await fetch(`/api/v1/s02${path}`, {
    ...options,
    headers,
    cache: 'no-store',
    signal: AbortSignal.timeout(5000),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const err = new Error(data?.error?.message || `HTTP ${response.status} retrieval failure.`);
    err.status = response.status;
    err.code = data?.error?.code || 'error';
    throw err;
  }
  return data;
}

function renderMachines(machines) {
  if (!machinesGrid) return;
  if (!machines?.length) {
    machinesGrid.innerHTML = '<p class="notice">No machine state available for this run ID yet.</p>';
    return;
  }
  machinesGrid.innerHTML = machines.map(m => {
    const isStale = m.link_state === 'stale';
    const isFault = m.machine_status === 'fault' || m.fault_warning_visible;
    const maint = (m.maintenance_ids || []).length ? m.maintenance_ids.join(', ') : 'None';
    const cmdReport = m.latest_command_report;
    const disableBtns = isStale ? 'disabled title="Control denied: link is stale"' : '';
    return `<article class="s02-card ${isFault ? 's02-fault' : ''} ${isStale ? 's02-stale' : ''}" data-machine="${esc(m.device_id)}">
      <div class="s02-card-head">
        <h3>${esc(m.device_id)}</h3>
        <span class="s02-pill ${isStale ? 'pill-danger' : 'pill-ok'}">Link: ${esc(m.link_state)}</span>
      </div>
      ${isFault ? '<p class="s02-alert alert-fault" role="alert">FAULT WARNING: Machine requires supervisor attention &amp; alarm!</p>' : ''}
      ${isStale ? '<p class="s02-alert alert-stale" role="alert">STALE LINK ALERT: Connection lost — remote control denied.</p>' : ''}
      <dl class="s02-metrics">
        <div><dt>Temperature / Fan</dt><dd><strong>${esc(m.temperature_deg_c)} deg C</strong> (Fan: <code>${esc(m.cooling_fan)}</code>)</dd></div>
        <div><dt>Vibration / Speed</dt><dd><strong>${esc(m.vibration_mm_s)} mm/s</strong> (${esc(m.machine_control)} · <code>${esc(m.speed_rpm)} rpm</code>)</dd></div>
        <div><dt>Status / Alarm</dt><dd><strong>${esc(m.machine_status)}</strong> (Alarm: <code>${esc(m.warning_alarm)}</code>)</dd></div>
        <div><dt>Batch / Conveyor</dt><dd><strong>${esc(m.production_count)} / ${esc(m.target_count)} items</strong> (${esc(m.conveyor_control)} · <code>${esc(m.throughput_items_min)} items/min</code>)</dd></div>
        <div><dt>Maintenance IDs</dt><dd><code>${esc(maint)}</code></dd></div>
        <div><dt>Latest Event ID</dt><dd><code class="s02-eid">${esc(m.last_event_id || '—')}</code></dd></div>
      </dl>
      ${cmdReport ? `<p class="s02-report">Reported state: <strong>${esc(cmdReport.reported_state)}</strong> (answers <code>${esc(cmdReport.command_event_id)}</code>) — ${esc(cmdReport.simulated_effect)}</p>` : ''}
      <div class="s02-actions">
        <button type="button" data-cmd="start fan" data-device="${esc(m.device_id)}" ${disableBtns}>Start Fan</button>
        <button type="button" data-cmd="slow machine" data-device="${esc(m.device_id)}" ${disableBtns}>Slow Machine</button>
        <button type="button" data-cmd="activate alarm" data-device="${esc(m.device_id)}" ${disableBtns}>Activate Alarm</button>
        <button type="button" data-cmd="stop conveyor" data-device="${esc(m.device_id)}" ${disableBtns}>Stop Conveyor</button>
      </div>
    </article>`;
  }).join('');
}

function renderEvents(items) {
  if (!eventsBody) return;
  if (!items?.length) {
    eventsBody.innerHTML = '<tr><td colspan="7">No S02 telemetry events stored for this run yet.</td></tr>';
    return;
  }
  eventsBody.innerHTML = items.map(ev => {
    const typedInput = ev.input_numeric != null ? `${ev.input_numeric} ${ev.input_unit || ''}` : `${ev.input_text || ''} (${ev.input_unit || ''})`;
    return `<tr>
      <td><code class="s02-eid">${esc(ev.event_id)}</code></td>
      <td>${esc(ev.device_id)}</td>
      <td>${esc(ev.sensor_field)}</td>
      <td>${esc(typedInput.trim())}</td>
      <td><strong>${esc(ev.processed_value)}</strong> <small>${esc(ev.processed_unit)}</small></td>
      <td><code>${esc(ev.status)}</code></td>
      <td>${esc(localTime(ev.observed_at))}</td>
    </tr>`;
  }).join('');
}

async function refreshFactory() {
  if (!machinesGrid) return;
  const requestedRun = runInput?.value.trim() || '';
  const machineQuery = requestedRun ? `?run_id=${encodeURIComponent(requestedRun)}` : '';
  try {
    const machineData = await s02Fetch(`/machines${machineQuery}`);
    const activeRun = requestedRun || machineData.run_id || '';
    const eventQuery = activeRun ? `?run_id=${encodeURIComponent(activeRun)}` : '';
    const eventData = await s02Fetch(`/events${eventQuery}`);
    if (runInput && !requestedRun && machineData.run_id) {
      runInput.placeholder = `Active: ${machineData.run_id}`;
    }
    errorBanner.textContent = '';
    statusBanner.textContent = `Active run: ${machineData.run_id} · Showing ${eventData.total} event(s).`;
    renderMachines(machineData.machines);
    renderEvents(eventData.items);
  } catch (err) {
    errorBanner.textContent = `Retrieval error (HTTP ${err.status || 503}): ${err.message}`;
    statusBanner.textContent = '';
  }
}

machinesGrid?.addEventListener('click', async event => {
  const btn = event.target.closest('button[data-cmd]');
  if (!btn) return;
  const deviceId = btn.dataset.device;
  const command = btn.dataset.cmd;
  const runId = runInput?.value.trim() || undefined;
  errorBanner.textContent = '';
  statusBanner.textContent = `Sending '${command}' to ${deviceId} as ${roleSelect.value}...`;
  try {
    const res = await s02Fetch('/commands', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({device_id: deviceId, command, run_id: runId, role: roleSelect.value}),
    });
    statusBanner.textContent = `Command ${res.command_event_id} accepted (${res.state}). Waiting for device state report...`;
    setTimeout(refreshFactory, 700);
  } catch (err) {
    errorBanner.textContent = `Command denied/failed (HTTP ${err.status || 400}): ${err.message}`;
  }
});

refreshBtn?.addEventListener('click', refreshFactory);
runInput?.addEventListener('change', refreshFactory);
refreshFactory();
setInterval(refreshFactory, 3000);
