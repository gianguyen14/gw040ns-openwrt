'use strict';
'require view';
'require fs';
'require ui';
'require poll';

var CMD = '/usr/sbin/gw040ns-accel';

function getStatus() {
	return fs.exec(CMD, [ 'status', '--json' ]).then(function(res) {
		try { return JSON.parse(res.stdout || '{}'); } catch (e) { return {}; }
	}).catch(function() { return {}; });
}

function row(label, value) {
	return E('tr', { 'class': 'tr' }, [
		E('td', { 'class': 'td left', 'width': '40%' }, label),
		E('td', { 'class': 'td left' }, (value != null && value !== '') ? String(value) : '-')
	]);
}

function isOn(v) { return v === 'Y' || v === '1' || v === 1 || v === true; }

/* what the engine does, not what was asked for */
function statusText(st) {
	var p = st.ppe || {}, left = parseInt(st.trial_left);
	if (p.fault == '1')
		return _('LOCKED until reboot (%s), software datapath').format(p.fault_reason || '?');
	if (!isOn(st.hw_offload))
		return st.fw_flow_offloading_hw == '1' ? _('Off, but the firewall still asks for it: press Disable') : _('Disabled - software datapath');
	if (p.running != '1')
		return _('Switched on, engine not running');
	return isNaN(left) ? _('RUNNING (experimental)') : _('RUNNING, trial: %d s left').format(left);
}

return view.extend({
	load: function() { return getStatus(); },

	renderTable: function(st) {
		var p = st.ppe || {};
		return E('table', { 'class': 'table', 'id': 'accel-status' }, [
			row(_('Available (kernel 950-40)'), st.available ? _('yes') : _('no')),
			row(_('Status'), statusText(st)),
			row(_('Flow kinds mask'), st.offload_mask + '  (1 IPv4 TCP, 2 IPv4 UDP, 4 IPv6 TCP, 8 IPv6 UDP)'),
			row(_('GPON offload'), st.gpon_dir == '1' ? _('LAN to GPON (upstream) only') : _('off')),
			row(_('Persistent across reboot'), _('no - always off after boot')),
			row(_('Firewall offload'), 'software=' + st.fw_flow_offloading + ' hardware=' + st.fw_flow_offloading_hw),
			row(_('PPE initialised'), p.ready),
			row(_('HW NAT running'), p.running),
			row(_('PPE engine (may be on from the boot on)'), p.engine),
			row(_('Registers as without the PPE'), p.sw_path),
			row(_('Fail-closed fault latched (reboot to clear)'), p.fault == '1' ? _('YES - PPE held off') + ': ' + p.fault_reason : _('no')),
			row(_('Last wipe: still bound / unreadable'), (p.last_stale || 0) + ' / ' + (p.last_unreadable || 0)),
			row(_('Active HW flows'), p.bound),
			row(_('Active GPON upstream HW flows'), p.bound_gpon_upstream),
			row(_('Software fallback: PCP-dependent VLAN'), p.gpon_pcp_reject),
			row(_('Software fallback: no GPON service'), p.gpon_lookup_miss),
			row(_('Software fallback: GPON offload off'), p.gpon_dir_reject),
			row(_('Software fallback: ingress not a LAN port (incl. GPON downstream)'), p.ingress_reject),
			row(_('Refused while disabled (replace/commit)'), (p.replace_gated || 0) + ' / ' + (p.commit_gated || 0)),
			row(_('OMCI revalidation updates / drops'), (p.gpon_revalidate_update || 0) + ' / ' + (p.gpon_revalidate_drop || 0)),
			row(_('Engine stops (disable / O5 loss / OMCI change)'), p.quiesce_events || 0),
			row(_('Refused while engine stopped'), p.commit_quiesced || 0),
			row(_('Flush runs / wiped bound entries / verify failures'), (p.flush_runs || 0) + ' / ' + (p.flushed_entries || 0) + ' / ' + (p.flush_verify_fail || 0)),
			row(_('Wipe retries / late write-backs / SRAM self-test failures'), (p.wipe_retry || 0) + ' / ' + (p.late_writeback || 0) + ' / ' + (p.sram_selftest_fail || 0))
		]);
	},

	runAction: function(action) {
		return fs.exec(CMD, [ action ]).then(function(res) {
			ui.showModal(_('Result'), [
				E('pre', { 'style': 'white-space:pre-wrap' }, (res.stdout || '') + (res.stderr || '')),
				E('div', { 'class': 'right' }, E('button', {
					'class': 'btn', 'click': function() { ui.hideModal(); location.reload(); }
				}, _('Close')))
			]);
		}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'error'); });
	},

	render: function(st) {
		var self = this;

		poll.add(function() {
			return getStatus().then(function(s) {
				var t = document.getElementById('accel-status');
				if (t) t.parentNode.replaceChild(self.renderTable(s), t);
			});
		}, 5);

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', _('EN7523 Hardware Acceleration')),
			E('div', { 'class': 'cbi-map-descr' }, _(
				'Host-programmed PPE flow offload (patch 950-40). ' +
				'EXPERIMENTAL and disabled by default: it has not been validated on physical hardware. ' +
				'Only LAN to GPON (upstream) flows are offloaded. It is never re-enabled automatically: every boot starts with it off. ' +
				'Enable starts a trial of 3 minutes: check the Internet and press Keep, or it goes back to software by itself. ' +
				'Disable restores the software path immediately. ' +
				'Wi-Fi (NPU/WHNAT) acceleration is not available on EN7523 with mt76.')),
			E('div', { 'class': 'cbi-section' }, [ this.renderTable(st) ]),
			E('div', { 'class': 'cbi-page-actions' }, [
				E('button', { 'class': 'btn cbi-button cbi-button-apply',
					'click': ui.createHandlerFn(this, function() {
						if (confirm(_('Try the experimental EN7523 hardware offload for 3 minutes?')))
							return self.runAction('enable');
					}) }, _('Try for 3 minutes')), ' ',
				E('button', { 'class': 'btn cbi-button cbi-button-apply',
					'click': ui.createHandlerFn(this, function() { return self.runAction('keep'); }) }, _('Keep until reboot')), ' ',
				E('button', { 'class': 'btn cbi-button cbi-button-reset',
					'click': ui.createHandlerFn(this, function() { return self.runAction('disable'); }) }, _('Disable now')), ' ',
				E('button', { 'class': 'btn cbi-button',
					'click': ui.createHandlerFn(this, function() { return self.runAction('validate'); }) }, _('Run validation'))
			])
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
