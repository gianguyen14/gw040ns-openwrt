'use strict';
'require view';
'require fs';
'require ui';
'require poll';
'require uci';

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
	load: function() {
		return Promise.all([ getStatus(), uci.load('gw040ns_accel').catch(function() {}) ])
			.then(function(r) { return r[0]; });
	},

	renderTable: function(st) {
		var p = st.ppe || {};
		return E('table', { 'class': 'table', 'id': 'accel-status' }, [
			row(_('Available (kernel 950-40)'), st.available ? _('yes') : _('no')),
			row(_('Status'), statusText(st)),
			row(_('Flow kinds mask'), st.offload_mask + '  (1 IPv4 TCP, 2 IPv4 UDP, 4 IPv6 TCP, 8 IPv6 UDP)'),
			row(_('GPON offload'), st.gpon_dir == '3' ? _('both directions') : st.gpon_dir == '1' ? _('LAN to GPON (upstream) only') : _('off')),
			row(_('Persistent across reboot'), uci.get('gw040ns_accel', 'main', 'auto') == '1' ? _('yes - starts some minutes after boot') : _('no - always off after boot')),
			row(_('Firewall offload'), 'software=' + st.fw_flow_offloading + ' hardware=' + st.fw_flow_offloading_hw),
			row(_('PPE initialised'), p.ready),
			row(_('HW NAT running'), p.running),
			row(_('PPE engine (may be on from the boot on)'), p.engine),
			row(_('Registers as without the PPE'), p.sw_path),
			row(_('Fail-closed fault latched (reboot to clear)'), p.fault == '1' ? _('YES - PPE held off') + ': ' + p.fault_reason : _('no')),
			row(_('Last wipe: still bound / unreadable'), (p.last_stale || 0) + ' / ' + (p.last_unreadable || 0)),
			row(_('Active HW flows'), p.bound),
			row(_('Active GPON upstream HW flows'), p.bound_gpon_upstream),
			row(_('Active Wi-Fi upload HW flows'), p.bound_wifi_upstream),
			row(_('Flow table wipes'), p.table_switches),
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

	/* only what is started the next time: nothing changes while HW NAT runs */
	setUpload: function(ev) {
		uci.set('gw040ns_accel', 'main', 'wifi_up', ev.target.checked ? '1' : '0');
		return uci.save().then(function() { return uci.apply(); }).catch(function(e) {
			ui.addNotification(null, E('p', e.message || String(e)), 'error');
		});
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
				'Forwarding in hardware: PPE (HW NAT), WED and NPU. EXPERIMENTAL and off by default. ' +
				'To use it for good, tick "Hardware flow offloading" on the firewall page: all three start then, and again after every boot. ' +
				'The buttons below are for trials of HW NAT alone: "Try" goes back to software after 3 minutes unless you press Keep. ' +
				'"Disable now" goes back to software at once, also for the next boot.')),
			E('div', { 'class': 'cbi-section' }, [ this.renderTable(st) ]),
			E('div', { 'class': 'cbi-section' }, [
				E('label', {}, [
					E('input', { 'type': 'checkbox',
						'checked': uci.get('gw040ns_accel', 'main', 'wifi_up') == '1' ? '' : null,
						'change': ui.createHandlerFn(this, 'setUpload') }), ' ',
					_('Wi-Fi uploads in hardware too, from the next start of hardware offloading (needs the NPU firmware)')
				])
			]),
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
