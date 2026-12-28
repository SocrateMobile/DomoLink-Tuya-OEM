/**
 * DomoLink Tuya OEM Custom Panel for Home Assistant
 * Glassmorphism Dark Theme matching DomoLink Suite
 * Version 2.0.0
 */

class DomolinkTuyaPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._activeTab = "devices"; // "devices" | "settings"
    this._selectedCategory = "all";
    this._selectedRoom = "all";
    this._selectedBrand = "all";
    this._searchQuery = "";
    this._showOnline = true;
    this._showOffline = true;
    this._dashboardData = {
      summary: { total_devices: 0, online_count: 0, offline_count: 0, lan_count: 0, account_count: 0 },
      accounts: [],
      devices: [],
      profiles: [],
    };
    this._expandedDps = new Set();
    this._expandedCards = new Set();
    this._refreshTimer = null;
    this._refreshIntervalMs = 10000;
    this._isScanning = false;
    this._isAddingAccount = false;
    this._otaModalDev = null;
    this._otaInProgressIds = new Set();
  }

  set panel(panel) {
    this._panel = panel;
  }

  set hass(hass) {
    const isFirst = !this._hass;
    this._hass = hass;
    if (isFirst) {
      this._init();
    }
  }

  connectedCallback() {
    this.render();
    this._startPeriodicRefresh();
  }

  disconnectedCallback() {
    this._stopPeriodicRefresh();
  }

  async _init() {
    this.render();
    await this._fetchDashboard();
  }

  _startPeriodicRefresh(intervalMs = 10000) {
    this._stopPeriodicRefresh();
    this._refreshIntervalMs = intervalMs;
    this._refreshTimer = setInterval(() => {
      this._fetchDashboard(false);
    }, intervalMs);
  }

  _stopPeriodicRefresh() {
    if (this._refreshTimer) {
      clearInterval(this._refreshTimer);
      this._refreshTimer = null;
    }
  }

  async _fetchDashboard(renderAfter = true) {
    if (!this._hass) return;
    try {
      const prevDevs = new Map(((this._dashboardData && this._dashboardData.devices) || []).map((d) => [d.id, d]));
      const resp = await this._hass.callWS({ type: "domolink_tuya_oem/get_dashboard" });
      if (resp) {
        const nextDevs = resp.devices || [];
        let otaChanged = false;
        let anyInProgress = false;
        const nextInProg = new Set();

        for (const d of nextDevs) {
          const prev = prevDevs.get(d.id);
          if (d.ota_in_progress) {
            anyInProgress = true;
            nextInProg.add(d.id);
          }
          if (
            !prev ||
            Boolean(prev.ota_in_progress) !== Boolean(d.ota_in_progress) ||
            Boolean(prev.ota_available) !== Boolean(d.ota_available) ||
            prev.ota_progress !== d.ota_progress ||
            prev.ota_current_version !== d.ota_current_version ||
            prev.ota_status !== d.ota_status
          ) {
            otaChanged = true;
          }
          if (this._otaInProgressIds.has(d.id) && !d.ota_in_progress) {
            if (d.ota_status === "failed") {
              this._showToast(`❌ Mise à jour échouée sur ${d.name || d.id}`, 5000);
            } else {
              this._showToast(
                `✅ Mise à jour terminée sur ${d.name || d.id}${d.ota_current_version ? ` (FW ${d.ota_current_version})` : ""} !`,
                5000
              );
            }
          }
        }
        this._otaInProgressIds = nextInProg;
        this._dashboardData = resp;

        // Speed up polling to 4s while an OTA is running, back to 10s when idle
        const desiredMs = anyInProgress ? 4000 : 10000;
        if (this._refreshIntervalMs !== desiredMs && this._refreshTimer) {
          this._startPeriodicRefresh(desiredMs);
        }

        if (renderAfter || (otaChanged && !this._otaModalDev)) {
          this.render();
        }
      }
    } catch (e) {
      console.error("[DomoLink-Tuya] Failed to fetch dashboard data:", e);
    }
  }

  _showToast(msg, duration = 3000) {
    const toast = this.shadowRoot.querySelector(".toast-bar");
    if (toast) {
      toast.textContent = msg;
      toast.classList.add("show");
      setTimeout(() => toast.classList.remove("show"), duration);
    }
  }

  _escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async _sendDpAction(deviceId, action, params = {}) {
    if (!this._hass) return;
    try {
      const res = await this._hass.callWS({
        type: "domolink_tuya_oem/send_dp_command",
        device_id: deviceId,
        action: action,
        params: params,
      });
      if (res && res.success) {
        this._showToast(`Action ${action} exécutée ✨`);
        await this._fetchDashboard(true);
      }
    } catch (e) {
      this._showToast(`❌ Erreur action: ${e.message || e}`);
    }
  }

  async _sendRawDp(deviceId, code, val) {
    if (!this._hass) return;
    // Optimistic UI update: reflect new DP state immediately (0 ms perceived latency)
    const dev = (this._dashboardData.devices || []).find((d) => d.id === deviceId);
    if (dev) {
      if (dev.raw_dps) dev.raw_dps[String(code)] = val;
      if (dev.parsed_dps && dev.parsed_dps[String(code)]) {
        dev.parsed_dps[String(code)].value = val;
      }
      this.render();
    }
    try {
      const res = await this._hass.callWS({
        type: "domolink_tuya_oem/send_dp_command",
        device_id: deviceId,
        code: code,
        value: val,
      });
      if (res && res.success) {
        this._fetchDashboard(true);
      } else {
        this._showToast(`❌ Échec commande DP ${code}`);
        await this._fetchDashboard(true);
      }
    } catch (e) {
      this._showToast(`❌ Erreur DP: ${e.message || e}`);
      await this._fetchDashboard(true);
    }
  }

  async _updateDeviceMeta(deviceId, customName, forcedType, ip, rtspUrl) {
    if (!this._hass) return;
    try {
      const payload = {
        type: "domolink_tuya_oem/update_device_meta",
        device_id: deviceId,
        custom_name: customName,
        forced_type: forcedType,
        ip: ip,
      };
      if (rtspUrl !== undefined) {
        if (rtspUrl.startsWith("camera.")) {
          payload.linked_camera_entity = rtspUrl;
        } else {
          payload.rtsp_url = rtspUrl;
        }
      }
      const res = await this._hass.callWS(payload);
      if (res && res.success) {
        this._showToast("✨ Appareil mis à jour avec succès !");
        await this._fetchDashboard(true);
      }
    } catch (e) {
      this._showToast(`❌ Erreur: ${e.message || e}`);
    }
  }

  async _scanLan() {
    if (!this._hass || this._isScanning) return;
    this._isScanning = true;
    this.render();
    try {
      const res = await this._hass.callWS({ type: "domolink_tuya_oem/scan_lan" });
      this._showToast(`📡 Scan LAN terminé : ${res.found_count} détecté(s), ${res.updated_count} assigné(s)`);
      await this._fetchDashboard(true);
    } catch (e) {
      this._showToast(`❌ Erreur scan: ${e.message || e}`);
    } finally {
      this._isScanning = false;
      this.render();
    }
  }

  async _addAccount(brand, username, password, countryCode) {
    if (!this._hass || this._isAddingAccount) return;
    this._isAddingAccount = true;
    this.render();
    try {
      const res = await this._hass.callWS({
        type: "domolink_tuya_oem/add_account",
        brand: brand,
        username: username,
        password: password,
        country_code: countryCode,
      });
      if (res && res.success) {
        this._showToast(`🎉 Compte ${res.title} connecté avec succès !`);
        await this._fetchDashboard(true);
      }
    } catch (e) {
      this._showToast(`❌ Erreur connexion: ${e.message || e}`);
    } finally {
      this._isAddingAccount = false;
      this.render();
    }
  }

  async _removeAccount(entryId) {
    if (!confirm("Voulez-vous vraiment déconnecter ce compte de Home Assistant ?")) return;
    try {
      const res = await this._hass.callWS({
        type: "domolink_tuya_oem/remove_account",
        entry_id: entryId,
      });
      if (res && res.success) {
        this._showToast("🗑️ Compte déconnecté");
        await this._fetchDashboard(true);
      }
    } catch (e) {
      this._showToast(`❌ Erreur déconnexion: ${e.message || e}`);
    }
  }

  render() {
    const summary = this._dashboardData.summary || {};
    const devices = this._filterDevices(this._dashboardData.devices || []);
    const accounts = this._dashboardData.accounts || [];
    const profiles = this._dashboardData.profiles || [];

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          color: #f0f6fc;
          font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
          background: #0d1117;
          min-height: 100vh;
          box-sizing: border-box;
          padding: 24px;
        }

        /* Glassmorphism containers */
        .glass-panel {
          background: rgba(22, 27, 34, 0.85);
          backdrop-filter: blur(20px);
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 16px;
          padding: 24px;
          box-shadow: 0 8px 32px rgba(0, 0, 0, 0.4);
        }

        /* Toast notifications */
        .toast-bar {
          position: fixed;
          top: 24px;
          right: 24px;
          background: #3b82f6;
          color: #ffffff;
          padding: 12px 24px;
          border-radius: 10px;
          font-size: 14px;
          font-weight: 600;
          box-shadow: 0 4px 20px rgba(59, 130, 246, 0.5);
          opacity: 0;
          transform: translateY(-20px);
          transition: all 0.3s ease;
          pointer-events: none;
          z-index: 9999;
        }
        .toast-bar.show {
          opacity: 1;
          transform: translateY(0);
        }

        /* Header */
        header {
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          align-items: center;
          gap: 20px;
          margin-bottom: 24px;
        }
        .brand-container {
          display: flex;
          align-items: center;
          gap: 16px;
        }
        .brand-logo {
          width: 52px;
          height: 52px;
          border-radius: 14px;
          background: linear-gradient(135deg, #3b82f6, #1d4ed8);
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 28px;
          box-shadow: 0 4px 16px rgba(59, 130, 246, 0.4);
        }
        .brand-text h1 {
          margin: 0;
          font-size: 24px;
          font-weight: 700;
          background: linear-gradient(90deg, #60a5fa, #93c5fd);
          -webkit-background-clip: text;
          -webkit-text-fill-color: transparent;
        }
        .brand-text p {
          margin: 4px 0 0;
          color: #8b949e;
          font-size: 13px;
        }

        /* Nav Tabs */
        .tabs {
          display: flex;
          gap: 8px;
          background: rgba(13, 17, 23, 0.8);
          padding: 6px;
          border-radius: 12px;
          border: 1px solid rgba(255, 255, 255, 0.08);
        }
        .tab-btn {
          background: transparent;
          border: none;
          color: #8b949e;
          font-size: 14px;
          font-weight: 600;
          padding: 8px 18px;
          border-radius: 8px;
          cursor: pointer;
          display: flex;
          align-items: center;
          gap: 8px;
          transition: all 0.2s ease;
        }
        .tab-btn:hover {
          color: #f0f6fc;
          background: rgba(255, 255, 255, 0.05);
        }
        .tab-btn.active {
          color: #ffffff;
          background: #3b82f6;
          box-shadow: 0 2px 10px rgba(59, 130, 246, 0.4);
        }

        /* Summary Stats Cards */
        .stats-row {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
          gap: 16px;
          margin-bottom: 24px;
        }
        .stat-card {
          background: rgba(22, 27, 34, 0.6);
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 12px;
          padding: 16px;
          display: flex;
          align-items: center;
          gap: 14px;
        }
        .stat-card.clickable {
          cursor: pointer;
          user-select: none;
          transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
        }
        .stat-card.clickable:hover {
          transform: translateY(-2px);
          box-shadow: 0 6px 20px rgba(0, 0, 0, 0.4);
        }
        .stat-card.filter-online.active {
          border-color: rgba(16, 185, 129, 0.45);
          background: rgba(16, 185, 129, 0.08);
          box-shadow: 0 0 16px rgba(16, 185, 129, 0.12);
        }
        .stat-card.filter-online.active:hover {
          border-color: #10b981;
          background: rgba(16, 185, 129, 0.16);
          box-shadow: 0 0 20px rgba(16, 185, 129, 0.25);
        }
        .stat-card.filter-online.disabled {
          opacity: 0.38;
          filter: grayscale(0.85);
          border-style: dashed;
          background: rgba(22, 27, 34, 0.3);
        }
        .stat-card.filter-offline.active {
          border-color: rgba(239, 68, 68, 0.45);
          background: rgba(239, 68, 68, 0.08);
          box-shadow: 0 0 16px rgba(239, 68, 68, 0.12);
        }
        .stat-card.filter-offline.active:hover {
          border-color: #ef4444;
          background: rgba(239, 68, 68, 0.16);
          box-shadow: 0 0 20px rgba(239, 68, 68, 0.25);
        }
        .stat-card.filter-offline.disabled {
          opacity: 0.38;
          filter: grayscale(0.85);
          border-style: dashed;
          background: rgba(22, 27, 34, 0.3);
        }
        .stat-icon {
          font-size: 26px;
          width: 44px;
          height: 44px;
          background: rgba(255, 255, 255, 0.05);
          border-radius: 10px;
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .stat-value {
          font-size: 20px;
          font-weight: 700;
          color: #f0f6fc;
        }
        .stat-label {
          font-size: 12px;
          color: #8b949e;
        }

        /* Filter Controls */
        .filters-bar {
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          align-items: center;
          gap: 14px;
          margin-bottom: 20px;
        }
        .filter-pills {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          align-items: center;
        }
        .room-select {
          background: rgba(22, 27, 34, 0.85);
          border: 1px solid rgba(255, 255, 255, 0.14);
          border-radius: 20px;
          color: #e6edf3;
          padding: 6px 14px;
          font-size: 13px;
          font-weight: 500;
          cursor: pointer;
          outline: none;
          transition: all 0.2s ease;
        }
        .room-select:hover, .room-select:focus {
          border-color: #3b82f6;
          box-shadow: 0 0 10px rgba(59, 130, 246, 0.3);
        }
        .pill {
          background: rgba(255, 255, 255, 0.05);
          color: #8b949e;
          border: 1px solid rgba(255, 255, 255, 0.08);
          padding: 6px 14px;
          border-radius: 20px;
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
          transition: all 0.2s ease;
        }
        .pill:hover {
          color: #f0f6fc;
          background: rgba(255, 255, 255, 0.1);
        }
        .pill.active {
          color: #ffffff;
          background: #3b82f6;
          border-color: #3b82f6;
        }
        .search-box {
          position: relative;
          min-width: 240px;
        }
        .search-input {
          width: 100%;
          background: rgba(13, 17, 23, 0.8);
          border: 1px solid rgba(255, 255, 255, 0.12);
          border-radius: 10px;
          padding: 8px 12px;
          color: #f0f6fc;
          font-size: 13px;
          outline: none;
          box-sizing: border-box;
        }
        .search-input:focus {
          border-color: #3b82f6;
        }

        /* Device Grid & Category Sections */
        .category-section {
          margin-bottom: 22px;
        }
        .category-section:last-child {
          margin-bottom: 0;
        }
        .category-section-header {
          display: flex;
          align-items: center;
          gap: 10px;
          margin: 0 0 12px 2px;
          padding-bottom: 8px;
          border-bottom: 1px solid rgba(255, 255, 255, 0.08);
        }
        .cat-icon-badge {
          width: 30px;
          height: 30px;
          border-radius: 10px;
          background: rgba(59, 130, 246, 0.14);
          border: 1px solid rgba(59, 130, 246, 0.28);
          display: inline-flex;
          align-items: center;
          justify-content: center;
          font-size: 16px;
          flex-shrink: 0;
        }
        .cat-title {
          font-size: 14px;
          font-weight: 700;
          color: #f0f6fc;
          letter-spacing: 0.01em;
        }
        .cat-count-pill {
          background: rgba(255, 255, 255, 0.08);
          color: #94a3b8;
          border-radius: 999px;
          padding: 2px 8px;
          font-size: 11px;
          font-weight: 700;
        }
        .device-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
          gap: 14px;
          align-items: start;
        }
        .device-card {
          background: rgba(22, 27, 34, 0.9);
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 16px;
          padding: 14px 16px;
          display: flex;
          flex-direction: column;
          gap: 0;
          transition: transform 0.2s ease, border-color 0.2s ease, background 0.2s ease;
        }
        .device-card.expanded {
          gap: 14px;
          border-color: rgba(59, 130, 246, 0.35);
          background: rgba(22, 27, 34, 0.96);
        }
        .device-card:hover {
          border-color: rgba(59, 130, 246, 0.45);
          transform: translateY(-1px);
        }
        .device-top {
          display: flex;
          gap: 14px;
          align-items: center;
          cursor: pointer;
          user-select: none;
        }
        .card-chevron {
          color: #8b949e;
          font-size: 13px;
          width: 24px;
          height: 24px;
          border-radius: 8px;
          display: flex;
          align-items: center;
          justify-content: center;
          background: rgba(255, 255, 255, 0.04);
          flex-shrink: 0;
          transition: transform 0.2s ease, color 0.2s ease, background 0.2s ease;
        }
        @keyframes tuyaFireHalo {
          0%, 100% {
            box-shadow: 0 0 6px rgba(239, 68, 68, 0.78), 0 0 14px rgba(249, 115, 22, 0.55), 0 0 22px rgba(251, 191, 36, 0.3);
            transform: scale(1);
          }
          50% {
            box-shadow: 0 0 10px rgba(239, 68, 68, 1), 0 0 22px rgba(249, 115, 22, 0.85), 0 0 32px rgba(251, 191, 36, 0.55);
            transform: scale(1.05);
          }
        }
        .badge-maj-fire {
          background: linear-gradient(135deg, #dc2626, #ea580c);
          color: #ffffff;
          border: 1px solid #fca5a5;
          padding: 2px 9px;
          border-radius: 999px;
          font-size: 10.5px;
          font-weight: 800;
          letter-spacing: 0.04em;
          cursor: pointer;
          white-space: nowrap;
          animation: tuyaFireHalo 1.6s ease-in-out infinite;
        }
        .badge-maj-running {
          background: linear-gradient(135deg, #ea580c, #f59e0b);
          color: #ffffff;
          border: 1px solid #fde68a;
          padding: 2px 9px;
          border-radius: 999px;
          font-size: 10.5px;
          font-weight: 800;
          white-space: nowrap;
          animation: tuyaFireHalo 1.1s ease-in-out infinite;
        }
        .fw-badge {
          font-size: 10px;
          font-weight: 600;
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          padding: 2px 6px;
          border-radius: 6px;
          background: rgba(148, 163, 184, 0.12);
          color: #cbd5e1;
          border: 1px solid rgba(148, 163, 184, 0.22);
          white-space: nowrap;
        }
        .ota-progress-wrap {
          margin-top: 8px;
          padding: 8px 10px;
          border-radius: 10px;
          background: rgba(234, 88, 12, 0.12);
          border: 1px solid rgba(249, 115, 22, 0.35);
          display: flex;
          flex-direction: column;
          gap: 5px;
        }
        .ota-progress-meta {
          display: flex;
          justify-content: space-between;
          align-items: center;
          font-size: 11px;
          font-weight: 700;
          color: #fed7aa;
        }
        .ota-progress-bar {
          width: 100%;
          height: 6px;
          border-radius: 999px;
          background: rgba(15, 23, 42, 0.65);
          overflow: hidden;
          position: relative;
        }
        @keyframes otaIndeterminate {
          0% { transform: translateX(-60%); }
          100% { transform: translateX(220%); }
        }
        .ota-progress-fill {
          height: 100%;
          border-radius: 999px;
          background: linear-gradient(90deg, #dc2626, #f97316, #fbbf24);
          transition: width 0.45s ease;
        }
        .ota-progress-fill.indeterminate {
          width: 40%;
          animation: otaIndeterminate 1.4s ease-in-out infinite;
        }
        .ota-modal-overlay {
          position: fixed;
          inset: 0;
          z-index: 9999;
          background: rgba(2, 6, 23, 0.72);
          backdrop-filter: blur(10px);
          -webkit-backdrop-filter: blur(10px);
          display: flex;
          align-items: center;
          justify-content: center;
          padding: 20px;
          animation: fadeInModal 0.18s ease-out;
        }
        @keyframes fadeInModal {
          from { opacity: 0; }
          to { opacity: 1; }
        }
        .ota-modal-card {
          width: 100%;
          max-width: 440px;
          background: linear-gradient(160deg, rgba(15, 23, 42, 0.96), rgba(30, 41, 59, 0.94));
          border: 1px solid rgba(249, 115, 22, 0.45);
          box-shadow: 0 24px 60px rgba(0, 0, 0, 0.65), 0 0 36px rgba(239, 68, 68, 0.22);
          border-radius: 20px;
          padding: 22px 24px;
          color: #f8fafc;
          display: flex;
          flex-direction: column;
          gap: 16px;
        }
        .ota-modal-head {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .ota-modal-title-wrap {
          display: flex;
          align-items: center;
          gap: 12px;
          min-width: 0;
        }
        .ota-modal-icon {
          width: 44px;
          height: 44px;
          border-radius: 12px;
          background: linear-gradient(135deg, rgba(220, 38, 38, 0.25), rgba(249, 115, 22, 0.25));
          border: 1px solid rgba(251, 146, 60, 0.5);
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 22px;
          overflow: hidden;
          flex-shrink: 0;
        }
        .ota-modal-icon img {
          width: 100%;
          height: 100%;
          object-fit: cover;
        }
        .ota-modal-close {
          background: rgba(255, 255, 255, 0.06);
          border: 1px solid rgba(255, 255, 255, 0.12);
          color: #94a3b8;
          width: 30px;
          height: 30px;
          border-radius: 9px;
          cursor: pointer;
          font-size: 14px;
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .ota-modal-close:hover {
          background: rgba(255, 255, 255, 0.14);
          color: #fff;
        }
        .ota-version-pill {
          display: flex;
          align-items: center;
          justify-content: center;
          gap: 12px;
          padding: 12px 14px;
          border-radius: 12px;
          background: rgba(15, 23, 42, 0.65);
          border: 1px solid rgba(148, 163, 184, 0.2);
          font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
          font-size: 13px;
          font-weight: 700;
        }
        .ota-ver-old { color: #94a3b8; }
        .ota-ver-arrow { color: #fb923c; font-size: 16px; }
        .ota-ver-new {
          color: #fef08a;
          background: rgba(234, 88, 12, 0.25);
          padding: 3px 9px;
          border-radius: 8px;
          border: 1px solid rgba(251, 146, 60, 0.45);
        }
        .ota-modal-desc {
          font-size: 12.5px;
          line-height: 1.5;
          color: #cbd5e1;
          background: rgba(255, 255, 255, 0.04);
          border-radius: 10px;
          padding: 10px 12px;
          max-height: 110px;
          overflow-y: auto;
        }
        .ota-modal-warn {
          font-size: 12px;
          line-height: 1.45;
          color: #fde68a;
          background: rgba(245, 158, 11, 0.12);
          border: 1px solid rgba(245, 158, 11, 0.3);
          border-radius: 10px;
          padding: 10px 12px;
        }
        .ota-modal-actions {
          display: flex;
          justify-content: flex-end;
          gap: 10px;
          margin-top: 2px;
        }
        .ota-btn-cancel {
          padding: 9px 16px;
          border-radius: 10px;
          border: 1px solid rgba(148, 163, 184, 0.28);
          background: rgba(255, 255, 255, 0.06);
          color: #e2e8f0;
          font-weight: 600;
          font-size: 13px;
          cursor: pointer;
        }
        .ota-btn-cancel:hover {
          background: rgba(255, 255, 255, 0.12);
        }
        .ota-btn-launch {
          padding: 9px 18px;
          border-radius: 10px;
          border: 1px solid #fca5a5;
          background: linear-gradient(135deg, #dc2626, #ea580c);
          color: #ffffff;
          font-weight: 800;
          font-size: 13px;
          cursor: pointer;
          box-shadow: 0 0 18px rgba(239, 68, 68, 0.45);
        }
        .ota-btn-launch:hover {
          filter: brightness(1.08);
        }
        .device-card:hover .card-chevron {
          color: #f0f6fc;
          background: rgba(59, 130, 246, 0.16);
        }
        .device-card.expanded .card-chevron {
          transform: rotate(180deg);
          color: #60a5fa;
          background: rgba(59, 130, 246, 0.18);
        }
        .device-details {
          display: flex;
          flex-direction: column;
          gap: 12px;
          padding-top: 12px;
          border-top: 1px solid rgba(255, 255, 255, 0.06);
        }
        .product-img-box {
          width: 56px;
          height: 56px;
          border-radius: 14px;
          background: rgba(255, 255, 255, 0.05);
          border: 1px solid rgba(255, 255, 255, 0.1);
          display: flex;
          align-items: center;
          justify-content: center;
          overflow: hidden;
          flex-shrink: 0;
          box-sizing: border-box;
        }
        .product-img-box.has-photo {
          background: rgba(255, 255, 255, 0.94);
          border: 1px solid rgba(255, 255, 255, 0.35);
          padding: 6px;
          box-shadow: 0 2px 8px rgba(0, 0, 0, 0.25);
        }
        .product-img {
          width: 100%;
          height: 100%;
          object-fit: contain;
          display: block;
          border-radius: 6px;
        }
        .product-fallback-icon {
          font-size: 26px;
        }
        .device-meta {
          flex: 1;
          min-width: 0;
        }
        .device-name {
          font-size: 15px;
          font-weight: 700;
          color: #f0f6fc;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .device-sub {
          display: flex;
          align-items: center;
          flex-wrap: wrap;
          gap: 6px;
          font-size: 12px;
          color: #8b949e;
          margin-top: 4px;
        }
        .brand-badge {
          background: rgba(148, 163, 184, 0.15);
          color: #e2e8f0;
          border: 1px solid rgba(148, 163, 184, 0.28);
          padding: 1px 7px;
          border-radius: 999px;
          font-size: 10px;
          font-weight: 700;
          letter-spacing: 0.02em;
        }
        .brand-badge.brand-tuya { background: rgba(249, 115, 22, 0.16); color: #fb923c; border-color: rgba(249, 115, 22, 0.35); }
        .brand-badge.brand-smartlife { background: rgba(14, 165, 233, 0.16); color: #38bdf8; border-color: rgba(14, 165, 233, 0.35); }
        .brand-badge.brand-calex { background: rgba(168, 85, 247, 0.16); color: #c084fc; border-color: rgba(168, 85, 247, 0.35); }
        .brand-badge.brand-konyks { background: rgba(16, 185, 129, 0.16); color: #34d399; border-color: rgba(16, 185, 129, 0.35); }
        .brand-badge.brand-lsc { background: rgba(245, 158, 11, 0.16); color: #fbbf24; border-color: rgba(245, 158, 11, 0.35); }
        .brand-badge.brand-nedis { background: rgba(99, 102, 241, 0.16); color: #818cf8; border-color: rgba(99, 102, 241, 0.35); }
        .brand-badge.brand-lidl { background: rgba(234, 179, 8, 0.16); color: #fde047; border-color: rgba(234, 179, 8, 0.35); }
        .brand-badge.brand-thanks { background: rgba(236, 72, 153, 0.16); color: #f472b6; border-color: rgba(236, 72, 153, 0.35); }
        .brand-badge.brand-avidsen { background: rgba(20, 184, 166, 0.16); color: #2dd4bf; border-color: rgba(20, 184, 166, 0.35); }
        .brand-badge.brand-woox { background: rgba(6, 182, 212, 0.16); color: #22d3ee; border-color: rgba(6, 182, 212, 0.35); }
        .brand-badge.brand-denver { background: rgba(239, 68, 68, 0.16); color: #f87171; border-color: rgba(239, 68, 68, 0.35); }
        .brand-badge.brand-princess { background: rgba(244, 63, 94, 0.16); color: #fb7185; border-color: rgba(244, 63, 94, 0.35); }
        .brand-badge.brand-klarstein { background: rgba(132, 204, 22, 0.16); color: #a3e635; border-color: rgba(132, 204, 22, 0.35); }
        .status-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
        }
        .status-dot.online {
          background: #10b981;
          box-shadow: 0 0 8px #10b981;
        }
        .status-dot.offline {
          background: #ef4444;
        }
        .lan-badge {
          background: rgba(245, 158, 11, 0.15);
          color: #fbbf24;
          border: 1px solid rgba(245, 158, 11, 0.3);
          border-radius: 4px;
          padding: 1px 5px;
          font-size: 10px;
          font-weight: 700;
        }
        .cloud-badge {
          background: rgba(59, 130, 246, 0.15);
          color: #60a5fa;
          border: 1px solid rgba(59, 130, 246, 0.3);
          border-radius: 4px;
          padding: 1px 5px;
          font-size: 10px;
          font-weight: 700;
        }
        .header-summary {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          margin-top: 5px;
          font-size: 12px;
          font-weight: 600;
          color: #e2e8f0;
        }
        .summary-chip {
          display: inline-flex;
          align-items: center;
          gap: 4px;
          padding: 2px 8px;
          border-radius: 999px;
          font-size: 11px;
          font-weight: 700;
          background: rgba(255, 255, 255, 0.06);
          border: 1px solid rgba(255, 255, 255, 0.1);
          color: #f1f5f9;
        }
        .summary-chip.chip-on { background: rgba(16, 185, 129, 0.16); color: #34d399; border-color: rgba(16, 185, 129, 0.35); }
        .summary-chip.chip-off { background: rgba(148, 163, 184, 0.12); color: #94a3b8; border-color: rgba(148, 163, 184, 0.22); }
        .summary-chip.chip-temp { background: rgba(251, 146, 60, 0.14); color: #fdba74; border-color: rgba(251, 146, 60, 0.3); }
        .summary-chip.chip-hum { background: rgba(56, 189, 248, 0.14); color: #7dd3fc; border-color: rgba(56, 189, 248, 0.3); }
        .summary-chip.chip-ok { background: rgba(16, 185, 129, 0.14); color: #34d399; border-color: rgba(16, 185, 129, 0.3); }
        .summary-chip.chip-alert { background: rgba(239, 68, 68, 0.2); color: #f87171; border-color: rgba(239, 68, 68, 0.45); }
        .summary-chip.chip-cover { background: rgba(99, 102, 241, 0.16); color: #a5b4fc; border-color: rgba(99, 102, 241, 0.35); }
        .summary-chip.chip-climate { background: rgba(244, 63, 94, 0.16); color: #fda4af; border-color: rgba(244, 63, 94, 0.35); }

        /* Cover Controls */
        .cover-actions {
          display: grid;
          grid-template-columns: repeat(3, 1fr);
          gap: 8px;
        }
        .cover-btn {
          background: rgba(255, 255, 255, 0.06);
          border: 1px solid rgba(255, 255, 255, 0.12);
          color: #f1f5f9;
          border-radius: 10px;
          padding: 9px 6px;
          font-size: 12px;
          font-weight: 700;
          cursor: pointer;
          transition: background 0.15s ease, border-color 0.15s ease, transform 0.1s ease;
        }
        .cover-btn:hover {
          background: rgba(59, 130, 246, 0.22);
          border-color: rgba(59, 130, 246, 0.5);
        }
        .cover-btn:active { transform: scale(0.97); }
        .cover-btn.stop-btn {
          background: rgba(239, 68, 68, 0.12);
          border-color: rgba(239, 68, 68, 0.3);
          color: #fca5a5;
        }
        .cover-btn.stop-btn:hover {
          background: rgba(239, 68, 68, 0.26);
          border-color: rgba(239, 68, 68, 0.55);
        }

        /* Climate Thermostat Stepper */
        .climate-stepper {
          display: flex;
          align-items: center;
          justify-content: space-between;
          background: linear-gradient(145deg, rgba(30, 41, 59, 0.8), rgba(15, 23, 42, 0.9));
          border: 1px solid rgba(255, 255, 255, 0.1);
          border-radius: 12px;
          padding: 10px 14px;
          gap: 10px;
        }
        .step-btn {
          width: 34px;
          height: 34px;
          border-radius: 10px;
          border: 1px solid rgba(255, 255, 255, 0.14);
          background: rgba(255, 255, 255, 0.07);
          color: #f8fafc;
          font-size: 18px;
          font-weight: 700;
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
          transition: background 0.15s ease, border-color 0.15s ease;
        }
        .step-btn:hover {
          background: rgba(59, 130, 246, 0.25);
          border-color: rgba(59, 130, 246, 0.5);
        }
        .step-display {
          text-align: center;
          flex: 1;
        }
        .step-target {
          font-size: 22px;
          font-weight: 800;
          color: #f8fafc;
          line-height: 1.1;
        }
        .step-sub {
          font-size: 11px;
          color: #94a3b8;
          margin-top: 2px;
        }

        /* Clickable Mode / Speed Pill Selectors */
        .mode-group {
          display: flex;
          flex-direction: column;
          gap: 6px;
        }
        .mode-group-label {
          font-size: 11px;
          font-weight: 600;
          color: #94a3b8;
        }
        .mode-pills {
          display: flex;
          flex-wrap: wrap;
          gap: 6px;
        }
        .mode-pill {
          background: rgba(255, 255, 255, 0.05);
          border: 1px solid rgba(255, 255, 255, 0.1);
          color: #cbd5e1;
          border-radius: 999px;
          padding: 5px 11px;
          font-size: 11px;
          font-weight: 600;
          cursor: pointer;
          transition: all 0.15s ease;
        }
        .mode-pill:hover {
          background: rgba(59, 130, 246, 0.18);
          border-color: rgba(59, 130, 246, 0.4);
          color: #f8fafc;
        }
        .mode-pill.active {
          background: rgba(59, 130, 246, 0.28);
          border-color: #60a5fa;
          color: #ffffff;
          box-shadow: 0 0 10px rgba(59, 130, 246, 0.25);
        }

        /* Safe Lock Unlock Button */
        .lock-unlock-btn {
          width: 100%;
          background: rgba(245, 158, 11, 0.15);
          border: 1px solid rgba(245, 158, 11, 0.4);
          color: #fbbf24;
          border-radius: 10px;
          padding: 9px 12px;
          font-size: 12px;
          font-weight: 700;
          cursor: pointer;
          transition: background 0.15s ease;
        }
        .lock-unlock-btn:hover {
          background: rgba(245, 158, 11, 0.28);
        }

        /* Production Sensor & KPI Cards */
        .sensor-hero-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
          gap: 10px;
        }
        .sensor-kpi {
          background: linear-gradient(145deg, rgba(30, 41, 59, 0.75), rgba(15, 23, 42, 0.85));
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 12px;
          padding: 12px;
          display: flex;
          flex-direction: column;
          gap: 6px;
        }
        .sensor-kpi.kpi-temp-cold { border-color: rgba(56, 189, 248, 0.35); background: linear-gradient(145deg, rgba(14, 116, 144, 0.22), rgba(15, 23, 42, 0.88)); }
        .sensor-kpi.kpi-temp-comfort { border-color: rgba(16, 185, 129, 0.35); background: linear-gradient(145deg, rgba(6, 95, 70, 0.24), rgba(15, 23, 42, 0.88)); }
        .sensor-kpi.kpi-temp-warm { border-color: rgba(245, 158, 11, 0.38); background: linear-gradient(145deg, rgba(180, 83, 9, 0.24), rgba(15, 23, 42, 0.88)); }
        .sensor-kpi.kpi-temp-hot { border-color: rgba(239, 68, 68, 0.42); background: linear-gradient(145deg, rgba(153, 27, 27, 0.28), rgba(15, 23, 42, 0.88)); }
        .sensor-kpi.kpi-hum { border-color: rgba(56, 189, 248, 0.32); background: linear-gradient(145deg, rgba(2, 132, 199, 0.18), rgba(15, 23, 42, 0.88)); }
        .sensor-kpi.kpi-bat-high { border-color: rgba(16, 185, 129, 0.3); }
        .sensor-kpi.kpi-bat-mid { border-color: rgba(245, 158, 11, 0.35); }
        .sensor-kpi.kpi-bat-low { border-color: rgba(239, 68, 68, 0.45); background: linear-gradient(145deg, rgba(153, 27, 27, 0.22), rgba(15, 23, 42, 0.88)); }
        .kpi-top {
          display: flex;
          align-items: center;
          justify-content: space-between;
          font-size: 11px;
          font-weight: 600;
          color: #94a3b8;
        }
        .kpi-value {
          font-size: 22px;
          font-weight: 800;
          color: #f8fafc;
          letter-spacing: -0.02em;
          line-height: 1.1;
        }
        .kpi-value.kpi-sm {
          font-size: 16px;
        }
        .kpi-bar {
          width: 100%;
          height: 5px;
          border-radius: 999px;
          background: rgba(255, 255, 255, 0.08);
          overflow: hidden;
        }
        .kpi-bar-fill {
          height: 100%;
          border-radius: 999px;
          transition: width 0.3s ease;
        }
        .status-banner {
          display: flex;
          align-items: center;
          justify-content: space-between;
          padding: 10px 14px;
          border-radius: 10px;
          font-size: 13px;
          font-weight: 700;
        }
        .status-banner.ok {
          background: rgba(16, 185, 129, 0.14);
          border: 1px solid rgba(16, 185, 129, 0.32);
          color: #34d399;
        }
        .status-banner.alert {
          background: rgba(239, 68, 68, 0.18);
          border: 1px solid rgba(239, 68, 68, 0.45);
          color: #f87171;
        }

        /* Controls Section */
        .controls-box {
          background: rgba(13, 17, 23, 0.6);
          border-radius: 12px;
          padding: 14px;
          display: flex;
          flex-direction: column;
          gap: 12px;
        }
        .control-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .control-label {
          font-size: 12px;
          font-weight: 600;
          color: #8b949e;
        }

        /* Toggle Button */
        .toggle-switch {
          position: relative;
          display: inline-block;
          width: 44px;
          height: 24px;
        }
        .toggle-switch input {
          opacity: 0;
          width: 0;
          height: 0;
        }
        .slider-round {
          position: absolute;
          cursor: pointer;
          top: 0;
          left: 0;
          right: 0;
          bottom: 0;
          background-color: rgba(255, 255, 255, 0.15);
          transition: 0.3s;
          border-radius: 24px;
        }
        .slider-round:before {
          position: absolute;
          content: "";
          height: 18px;
          width: 18px;
          left: 3px;
          bottom: 3px;
          background-color: white;
          transition: 0.3s;
          border-radius: 50%;
        }
        input:checked + .slider-round {
          background-color: #3b82f6;
        }
        input:checked + .slider-round:before {
          transform: translateX(20px);
        }

        /* Sliders */
        .range-slider {
          flex: 1;
          accent-color: #3b82f6;
          cursor: pointer;
        }

        /* Color Picker */
        .color-picker {
          border: none;
          width: 32px;
          height: 32px;
          border-radius: 50%;
          cursor: pointer;
          background: transparent;
        }

        /* Metrics Grid for plugs/sensors */
        .metrics-grid {
          display: grid;
          grid-template-columns: repeat(2, 1fr);
          gap: 8px;
        }
        .metric-item {
          background: rgba(255, 255, 255, 0.04);
          padding: 8px 10px;
          border-radius: 8px;
          display: flex;
          flex-direction: column;
        }
        .metric-val {
          font-size: 14px;
          font-weight: 700;
          color: #f0f6fc;
        }
        .metric-lbl {
          font-size: 11px;
          color: #8b949e;
        }

        /* Camera Box */
        .camera-preview-box {
          position: relative;
          width: 100%;
          height: 148px;
          border-radius: 12px;
          background: radial-gradient(circle at center, #1e293b 0%, #0b1120 100%);
          border: 1px solid rgba(255, 255, 255, 0.07);
          overflow: hidden;
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .camera-img {
          width: 100%;
          height: 100%;
          object-fit: cover;
          display: block;
        }
        .camera-img.is-fallback-icon {
          width: 104px;
          height: 104px;
          object-fit: contain;
          background: rgba(255, 255, 255, 0.94);
          padding: 10px;
          box-sizing: border-box;
          border-radius: 16px;
          box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
        }
        .live-stream-btn {
          position: absolute;
          bottom: 8px;
          right: 8px;
          background: #ef4444;
          color: white;
          border: none;
          padding: 4px 10px;
          border-radius: 6px;
          font-size: 11px;
          font-weight: 700;
          cursor: pointer;
        }

        /* DP Inspector Accordion */
        .dp-inspector {
          border-top: 1px solid rgba(255, 255, 255, 0.06);
          padding-top: 10px;
        }
        .dp-toggle-btn {
          width: 100%;
          background: transparent;
          border: none;
          color: #60a5fa;
          font-size: 12px;
          font-weight: 600;
          cursor: pointer;
          display: flex;
          justify-content: space-between;
          align-items: center;
          padding: 4px 0;
        }
        .dp-table {
          width: 100%;
          table-layout: fixed;
          border-collapse: collapse;
          font-size: 11px;
          margin-top: 8px;
        }
        .dp-table th {
          text-align: left;
          color: #8b949e;
          padding: 4px 6px;
          border-bottom: 1px solid rgba(255, 255, 255, 0.08);
        }
        .dp-table td {
          padding: 4px 6px;
          border-bottom: 1px solid rgba(255, 255, 255, 0.04);
          max-width: 160px;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }
        .dp-code {
          color: #f59e0b;
          font-family: monospace;
        }

        /* Settings Tab Styles */
        .settings-section {
          margin-bottom: 32px;
        }
        .section-title {
          font-size: 18px;
          font-weight: 700;
          color: #f0f6fc;
          margin-bottom: 16px;
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .account-card {
          background: rgba(22, 27, 34, 0.8);
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 12px;
          padding: 16px;
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin-bottom: 12px;
        }
        .btn-action {
          background: rgba(255, 255, 255, 0.08);
          color: #f0f6fc;
          border: 1px solid rgba(255, 255, 255, 0.12);
          padding: 8px 14px;
          border-radius: 8px;
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
          display: flex;
          align-items: center;
          gap: 6px;
          transition: all 0.2s ease;
        }
        .btn-action:hover {
          background: rgba(59, 130, 246, 0.2);
          border-color: #3b82f6;
          color: #60a5fa;
        }
        .btn-action.danger:hover {
          background: rgba(239, 68, 68, 0.2);
          border-color: #ef4444;
          color: #f87171;
        }
        .btn-action.primary {
          background: #3b82f6;
          border-color: #3b82f6;
          color: #ffffff;
        }
        .btn-action.primary:hover {
          background: #2563eb;
        }

        /* Form Inputs */
        .form-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
          gap: 16px;
          margin-bottom: 16px;
        }
        .form-group {
          display: flex;
          flex-direction: column;
          gap: 6px;
        }
        .form-label {
          font-size: 12px;
          font-weight: 600;
          color: #8b949e;
        }
        .form-input, .form-select {
          background: rgba(13, 17, 23, 0.8);
          border: 1px solid rgba(255, 255, 255, 0.12);
          border-radius: 8px;
          padding: 9px 12px;
          color: #f0f6fc;
          font-size: 13px;
          outline: none;
        }
        .form-input:focus, .form-select:focus {
          border-color: #3b82f6;
        }

        /* Device table */
        .device-manage-table {
          width: 100%;
          border-collapse: collapse;
          font-size: 13px;
        }
        .device-manage-table th {
          text-align: left;
          padding: 10px 12px;
          color: #8b949e;
          border-bottom: 1px solid rgba(255, 255, 255, 0.08);
        }
        .device-manage-table td {
          padding: 12px;
          border-bottom: 1px solid rgba(255, 255, 255, 0.05);
          vertical-align: middle;
        }
        .ha-mobile-bar {
          display: none;
          align-items: center;
          gap: 12px;
          margin-bottom: 14px;
          padding: 10px 14px;
          border-radius: 12px;
          background: rgba(255, 255, 255, 0.04);
          border: 1px solid rgba(255, 255, 255, 0.08);
        }
        .ha-menu-btn {
          background: rgba(255, 255, 255, 0.08);
          border: 1px solid rgba(255, 255, 255, 0.16);
          color: #f0f6fc;
          font-size: 22px;
          line-height: 1;
          padding: 8px 12px;
          border-radius: 10px;
          cursor: pointer;
        }
        .ha-mobile-title {
          font-size: 17px;
          font-weight: 700;
          color: #f0f6fc;
        }
        @media (max-width: 870px) {
          .ha-mobile-bar {
            display: flex;
          }
        }
      </style>

      <div class="toast-bar"></div>

      <div class="ha-mobile-bar">
        <button class="ha-menu-btn" id="btn-ha-menu" aria-label="Menu Home Assistant">☰</button>
        <span class="ha-mobile-title">DomoLink Tuya</span>
      </div>

      <!-- Header -->
      <header>
        <div class="brand-container">
          <div class="brand-logo">⚡</div>
          <div class="brand-text">
            <h1>DomoLink Tuya OEM <span style="font-size: 11px; font-weight: 600; color: #58a6ff; background: rgba(56,139,253,0.14); border: 1px solid rgba(56,139,253,0.35); border-radius: 999px; padding: 2px 8px; vertical-align: middle; margin-left: 6px;">v3.2.8</span></h1>
            <p>Gestion intelligente, Décodage universel des DPs & Pilotage multi-marques</p>
          </div>
        </div>

        <div class="tabs">
          <button class="tab-btn ${this._activeTab === "devices" ? "active" : ""}" id="tab-devices">
            <span>📦</span> Appareils & Contrôles
          </button>
          <button class="tab-btn ${this._activeTab === "settings" ? "active" : ""}" id="tab-settings">
            <span>⚙️</span> Paramètres & Comptes
          </button>
        </div>
      </header>

      <!-- Stats Summary -->
      <div class="stats-row">
        <div class="stat-card clickable" id="stat-filter-total" title="Afficher tous les appareils (réinitialiser les filtres)">
          <div class="stat-icon">📱</div>
          <div>
            <div class="stat-value">${summary.total_devices || 0}</div>
            <div class="stat-label">Total Appareils</div>
          </div>
        </div>
        <div class="stat-card clickable filter-online ${this._showOnline ? "active" : "disabled"}" id="stat-filter-online" title="${this._showOnline ? "Cliquer pour masquer les appareils en ligne" : "Cliquer pour afficher les appareils en ligne"}">
          <div class="stat-icon" style="color: #10b981;">🟢</div>
          <div>
            <div class="stat-value">${summary.online_count || 0}</div>
            <div class="stat-label">En Ligne ${!this._showOnline ? "(Masqué)" : ""}</div>
          </div>
        </div>
        <div class="stat-card clickable filter-offline ${this._showOffline ? "active" : "disabled"}" id="stat-filter-offline" title="${this._showOffline ? "Cliquer pour masquer les appareils hors ligne" : "Cliquer pour afficher les appareils hors ligne"}">
          <div class="stat-icon" style="color: #ef4444;">🔴</div>
          <div>
            <div class="stat-value">${summary.offline_count || 0}</div>
            <div class="stat-label">Hors Ligne ${!this._showOffline ? "(Masqué)" : ""}</div>
          </div>
        </div>
        <div class="stat-card">
          <div class="stat-icon" style="color: #f59e0b;">⚡</div>
          <div>
            <div class="stat-value">${summary.lan_count || 0}</div>
            <div class="stat-label">Contrôle LAN Actif</div>
          </div>
        </div>
        <div class="stat-card">
          <div class="stat-icon">☁️</div>
          <div>
            <div class="stat-value">${summary.account_count || 0}</div>
            <div class="stat-label">Comptes Connectés</div>
          </div>
        </div>
      </div>

      <!-- Tab Content Area -->
      ${this._activeTab === "devices" ? this._renderDevicesTab(devices) : this._renderSettingsTab(accounts, profiles)}
      ${this._otaModalDev ? this._renderOtaModal(this._otaModalDev) : ""}
    `;

    this._bindEvents();
  }

  _renderOtaModal(dev) {
    const curVer = dev.ota_current_version || "Actuelle";
    const tgtVer = dev.ota_target_version || "Nouvelle version";
    const desc = (dev.ota_desc || "").trim();
    return `
      <div class="ota-modal-overlay" id="ota-modal-overlay">
        <div class="ota-modal-card" role="dialog" aria-modal="true" aria-label="Mise à jour firmware">
          <div class="ota-modal-head">
            <div class="ota-modal-title-wrap">
              <div class="ota-modal-icon">
                ${dev.icon_url ? `<img src="${this._escapeHtml(dev.icon_url)}" alt="" />` : "🔥"}
              </div>
              <div style="min-width:0;">
                <div style="font-size:15px;font-weight:800;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">Mise à jour Firmware</div>
                <div style="font-size:12px;color:#94a3b8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${this._escapeHtml(dev.name || dev.id)}${dev.brand_name ? ` · ${this._escapeHtml(dev.brand_name)}` : ""}</div>
              </div>
            </div>
            <button class="ota-modal-close" id="ota-modal-close" title="Fermer">✕</button>
          </div>
          <div class="ota-version-pill">
            <span class="ota-ver-old">FW ${this._escapeHtml(curVer)}</span>
            <span class="ota-ver-arrow">➜</span>
            <span class="ota-ver-new">FW ${this._escapeHtml(tgtVer)}</span>
          </div>
          ${desc ? `<div class="ota-modal-desc">${this._escapeHtml(desc)}</div>` : ""}
          <div class="ota-modal-warn">
            ⚠️ Ne débranchez pas l'appareil pendant l'installation. L'avancement s'affichera en temps réel directement sur la tuile.
          </div>
          <div class="ota-modal-actions">
            <button class="ota-btn-cancel" id="ota-modal-cancel">Annuler</button>
            <button class="ota-btn-launch" id="ota-modal-confirm">🔥 Lancer la mise à jour</button>
          </div>
        </div>
      </div>
    `;
  }

  _filterDevices(devices) {
    return devices.filter((dev) => {
      // Online / Offline filter
      const isOnline = Boolean(dev.online);
      if (isOnline && !this._showOnline) {
        return false;
      }
      if (!isOnline && !this._showOffline) {
        return false;
      }

      // Category filter
      if (this._selectedCategory !== "all" && dev.device_type !== this._selectedCategory) {
        return false;
      }
      // Room filter
      if (this._selectedRoom !== "all") {
        const room = dev.room_name || dev.room || "Non assigné";
        if (room !== this._selectedRoom) {
          return false;
        }
      }
      // Search query
      if (this._searchQuery) {
        const q = this._searchQuery.toLowerCase();
        const n = (dev.name || "").toLowerCase();
        const p = (dev.product_name || "").toLowerCase();
        const id = (dev.id || "").toLowerCase();
        if (!n.includes(q) && !p.includes(q) && !id.includes(q)) {
          return false;
        }
      }
      return true;
    });
  }

  _renderDevicesTab(devices) {
    const allDevs = this._dashboardData.devices || [];
    const rooms = Array.from(new Set(allDevs.map((d) => d.room_name || d.room).filter(Boolean))).sort();

    return `
      <!-- Filters and Search -->
      <div class="filters-bar">
        <div class="filter-pills">
          <div class="pill ${this._selectedCategory === "all" ? "active" : ""}" data-cat="all">Tous (${devices.length})</div>
          <div class="pill ${this._selectedCategory === "light" ? "active" : ""}" data-cat="light">💡 Éclairages</div>
          <div class="pill ${this._selectedCategory === "switch" ? "active" : ""}" data-cat="switch">🔌 Prises & Switchs</div>
          <div class="pill ${this._selectedCategory === "camera" ? "active" : ""}" data-cat="camera">📹 Caméras</div>
          <div class="pill ${this._selectedCategory === "sensor" ? "active" : ""}" data-cat="sensor">🌡️ Capteurs</div>
          <div class="pill ${this._selectedCategory === "security" ? "active" : ""}" data-cat="security">🛡️ Sécurité</div>
          <div class="pill ${this._selectedCategory === "climate" ? "active" : ""}" data-cat="climate">❄️ Climatisation</div>
          <div class="pill ${this._selectedCategory === "cover" ? "active" : ""}" data-cat="cover">🪟 Volets</div>
          <div class="pill ${this._selectedCategory === "pet" ? "active" : ""}" data-cat="pet">🐱 Animalerie</div>
          <div class="pill ${this._selectedCategory === "irrigation" ? "active" : ""}" data-cat="irrigation">💧 Arrosage</div>
          <div class="pill ${this._selectedCategory === "lock" ? "active" : ""}" data-cat="lock">🔐 Serrures</div>
          <div class="pill ${this._selectedCategory === "appliance" ? "active" : ""}" data-cat="appliance">🍳 Électroménager</div>
          <div class="pill ${this._selectedCategory === "ev" ? "active" : ""}" data-cat="ev">🚗 Véhicules & EV</div>
          <button class="pill" id="btn-check-ota-top" style="border-color:rgba(239,68,68,.55);color:#fca5a5;cursor:pointer;" title="Scanner les mises à jour firmware Tuya sur tous les appareils en ligne">⬆️ Vérifier MAJ</button>

          ${rooms.length > 0 ? `
            <select class="room-select" id="select-room-filter" title="Filtrer par pièce">
              <option value="all" ${this._selectedRoom === "all" ? "selected" : ""}>🏠 Toutes les pièces</option>
              ${rooms.map((r) => `<option value="${this._escapeHtml(r)}" ${this._selectedRoom === r ? "selected" : ""}>📍 ${this._escapeHtml(r)}</option>`).join("")}
            </select>
          ` : ""}
        </div>

        <div class="search-box">
          <input type="text" class="search-input" id="search-devices" placeholder="🔍 Rechercher un appareil..." value="${this._escapeHtml(this._searchQuery)}" />
        </div>
      </div>

      <!-- Devices Grid -->
      <div id="devices-container">
        ${this._renderGroupedDevices(devices)}
      </div>
    `;
  }

  _renderGroupedDevices(devices) {
    if (!devices || devices.length === 0) {
      return `
        <div class="glass-panel" style="text-align: center; padding: 60px 20px;">
          <div style="font-size: 40px; margin-bottom: 12px;">🔍</div>
          <div style="font-size: 16px; font-weight: 600;">Aucun appareil correspondant</div>
          <div style="color: #8b949e; margin-top: 6px;">Vérifiez vos filtres ou ajoutez un compte depuis l'onglet Paramètres.</div>
        </div>
      `;
    }

    if (this._selectedCategory !== "all") {
      return `
        <div class="device-grid">
          ${devices.map((dev) => this._renderDeviceCard(dev)).join("")}
        </div>
      `;
    }

    const catDefs = [
      { key: "light", icon: "💡", label: "Éclairages" },
      { key: "switch", icon: "🔌", label: "Prises & Switchs" },
      { key: "cover", icon: "🪟", label: "Volets & Stores" },
      { key: "climate", icon: "❄️", label: "Climatisation & Chauffage" },
      { key: "camera", icon: "📹", label: "Caméras" },
      { key: "sensor", icon: "🌡️", label: "Capteurs" },
      { key: "security", icon: "🛡️", label: "Sécurité" },
      { key: "pet", icon: "🐱", label: "Animalerie & Litières" },
      { key: "irrigation", icon: "💧", label: "Arrosage" },
      { key: "lock", icon: "🔐", label: "Serrures" },
      { key: "appliance", icon: "🍳", label: "Électroménager & TV" },
      { key: "ev", icon: "🚗", label: "Véhicules & EV" },
      { key: "other", icon: "📱", label: "Autres appareils" },
    ];
    const knownKeys = new Set(catDefs.map((c) => c.key));
    const groups = new Map(catDefs.map((c) => [c.key, []]));
    for (const dev of devices) {
      const k = knownKeys.has(dev.device_type) ? dev.device_type : "other";
      groups.get(k).push(dev);
    }

    return catDefs
      .filter((c) => (groups.get(c.key) || []).length > 0)
      .map((c) => {
        const items = groups.get(c.key);
        return `
          <section class="category-section" data-cat-section="${c.key}">
            <div class="category-section-header">
              <span class="cat-icon-badge">${c.icon}</span>
              <span class="cat-title">${c.label}</span>
              <span class="cat-count-pill">${items.length}</span>
            </div>
            <div class="device-grid">
              ${items.map((dev) => this._renderDeviceCard(dev)).join("")}
            </div>
          </section>
        `;
      })
      .join("");
  }

  _decodePhaseB64(b64) {
    if (!b64 || typeof b64 !== "string") return null;
    try {
      const bin = atob(b64);
      if (bin.length < 8) return null;
      const b = Array.from(bin, (c) => c.charCodeAt(0));
      return {
        voltV: (((b[0] << 8) | b[1]) / 10).toFixed(1),
        currentA: (((b[2] << 16) | (b[3] << 8) | b[4]) / 1000).toFixed(2),
        powerW: ((b[5] << 16) | (b[6] << 8) | b[7]).toFixed(1),
      };
    } catch (_) {
      return null;
    }
  }

  _decodeTuyaHsvHex(rawColor) {
    if (!rawColor || typeof rawColor !== "string") return "#ff9900";
    let h = 0, s = 1, v = 1;
    try {
      if (rawColor.startsWith("{")) {
        const obj = JSON.parse(rawColor);
        h = Number(obj.h || 0);
        s = Number(obj.s || 255) / (Number(obj.s || 0) > 255 ? 1000 : 255);
        v = Number(obj.v || 255) / (Number(obj.v || 0) > 255 ? 1000 : 255);
      } else if (rawColor.length === 12) {
        // v2 hex: HHHH SSSS VVVV (0-360, 0-1000, 0-1000)
        h = parseInt(rawColor.slice(0, 4), 16);
        s = parseInt(rawColor.slice(4, 8), 16) / 1000;
        v = parseInt(rawColor.slice(8, 12), 16) / 1000;
      } else if (rawColor.length === 14) {
        // v1 hex: RRGGBB HHHH SS VV
        return "#" + rawColor.slice(0, 6);
      } else {
        return "#ff9900";
      }
      const c = v * s;
      const x = c * (1 - Math.abs(((h / 60) % 2) - 1));
      const m = v - c;
      let r = 0, g = 0, b = 0;
      if (h < 60) [r, g, b] = [c, x, 0];
      else if (h < 120) [r, g, b] = [x, c, 0];
      else if (h < 180) [r, g, b] = [0, c, x];
      else if (h < 240) [r, g, b] = [0, x, c];
      else if (h < 300) [r, g, b] = [x, 0, c];
      else [r, g, b] = [c, 0, x];
      const toHex = (n) => Math.max(0, Math.min(255, Math.round((n + m) * 255))).toString(16).padStart(2, "0");
      return `#${toHex(r)}${toHex(g)}${toHex(b)}`;
    } catch (_) {
      return "#ff9900";
    }
  }

  _translateEnumValue(val) {
    const map = {
      high: "Élevée", middle: "Moyenne", mid: "Moyenne", medium: "Moyenne", low: "Faible",
      normal: "Normal", alarm: "Alerte", open: "Ouvert", close: "Fermé", stop: "Stop",
      on: "Actif", off: "Inactif", auto: "Auto", manual: "Manuel", eco: "Éco",
      comfort: "Confort", comfortable1: "Confort -1°C", comfortable2: "Confort -2°C",
      hot: "Confort", anti_frost: "Hors-gel", frost: "Hors-gel", heat: "Chaud",
      cool: "Froid", cold: "Hors-gel", dry: "Déshumid.", fan: "Ventil.", sleep: "Nuit",
      turbo: "Turbo", strong: "Fort", white: "Blanc", colour: "Couleur", color: "Couleur",
      scene: "Scène", music: "Musique", smart: "Smart", fresh: "Frais",
    };
    const low = String(val || "").toLowerCase();
    return map[low] || (String(val).charAt(0).toUpperCase() + String(val).slice(1));
  }

  _extractTelemetry(dev, rawDps) {
    const parsed = dev.parsed_dps || {};
    const out = {
      temp: null,
      tempUnit: "°C",
      targetTemp: null,
      targetTempDp: null,
      targetTempScale: 1,
      targetTempMin: 5,
      targetTempMax: 35,
      targetTempStep: 0.5,
      climateMode: null,
      climateModeDp: null,
      climateModes: [],
      hum: null,
      batPct: null,
      batState: null,
      powerW: null,
      voltV: null,
      currentA: null,
      energyKwh: null,
      alarm: null,
      alarmLabel: null,
      doorOpen: null,
      motion: null,
      lockUnlocked: null,
      unlockDp: null,
      manualLockDp: null,
      autoLockDp: null,
      autoLockVal: null,
      alarmSwitchDp: null,
      alarmSwitchVal: null,
      coverPos: null,
      coverControlDp: null,
      coverPosDp: null,
      pm25: null,
      filterLife: null,
      brightPct: null,
      isOn: null,
      gangs: [],
    };

    const normTemp = (v) => {
      const n = Number(v);
      if (Number.isNaN(n)) return null;
      return Math.abs(n) > 65 ? Number((n / 10).toFixed(1)) : Number(n.toFixed(1));
    };
    const normHum = (v) => {
      const n = Number(v);
      if (Number.isNaN(n)) return null;
      return n > 100 ? Number((n / 10).toFixed(1)) : Number(n.toFixed(1));
    };

    for (const [dpId, p] of Object.entries(parsed)) {
      const code = String(p.code || dpId).toLowerCase();
      const name = String(p.name || "").toLowerCase();
      const unit = String(p.unit || "");
      const val = p.value;

      if (dev.device_type === "cover" && (code === "control" || code === "mach_operate")) {
        out.coverControlDp = dpId;
      } else if (dev.device_type === "cover" && (code === "percent_state" || code === "percent_control" || code === "position" || (unit === "%" && typeof val === "number"))) {
        const n = Number(val);
        if (!Number.isNaN(n)) {
          // Prefer real current position (percent_state) over target (percent_control)
          if (code === "percent_state" || out.coverPos === null) {
            out.coverPos = Math.max(0, Math.min(100, Math.round(n)));
          }
        }
        if (p.writable && (code === "percent_control" || code === "position" || !out.coverPosDp)) {
          out.coverPosDp = dpId;
        }
      } else if (out.temp === null && dev.device_type !== "cover" && (code.includes("temp_current") || code.includes("va_temperature") || name.includes("température") || name.includes("温度") || unit === "℃" || unit === "°C")) {
        if (!code.includes("max") && !code.includes("min") && !code.includes("alarm") && !code.includes("unit") && !code.includes("set")) {
          out.temp = normTemp(val);
        }
      } else if (out.hum === null && dev.device_type !== "cover" && (code.includes("humidity") || name.includes("humidité") || name.includes("湿度") || (unit === "%" && code.includes("hum")))) {
        if (!code.includes("max") && !code.includes("min") && !code.includes("alarm") && !code.includes("bat")) {
          out.hum = normHum(val);
        }
      } else if (code.includes("battery_percentage") || code === "battery" || (code.includes("battery") && typeof val === "number")) {
        const n = Number(val);
        if (!Number.isNaN(n)) out.batPct = Math.max(0, Math.min(100, Math.round(n)));
      } else if (code.includes("battery_state") || name.includes("batterie") || name.includes("电池")) {
        if (typeof val === "number") {
          out.batPct = Math.max(0, Math.min(100, Math.round(val)));
        } else if (val !== null && val !== undefined) {
          out.batState = String(val).toLowerCase();
        }
      } else if (code.includes("smoke_sensor") || code.includes("gas_sensor") || code.includes("watersensor")) {
        const s = String(val).toLowerCase();
        out.alarm = (s === "alarm" || s === "true" || s === "1" || s === "yes");
        out.alarmLabel = code.includes("smoke") ? "Fumée" : (code.includes("gas") ? "Gaz" : "Fuite d'eau");
      } else if (code.includes("doorcontact")) {
        out.doorOpen = Boolean(val);
      } else if (code === "pir" || code === "pir_state") {
        const s = String(val).toLowerCase();
        out.motion = (s === "pir" || s === "true" || s === "1" || s === "presence");
      } else if (code === "cur_power") {
        const n = Number(val);
        if (!Number.isNaN(n)) out.powerW = (n > 5000 ? n / 10 : (p.scale ? n : n * 0.1)).toFixed(1);
      } else if (code === "cur_voltage") {
        const n = Number(val);
        if (!Number.isNaN(n)) out.voltV = (n > 400 ? n / 10 : n).toFixed(1);
      } else if (code === "cur_current") {
        const n = Number(val);
        if (!Number.isNaN(n)) out.currentA = (n > 50 ? n / 1000 : n).toFixed(2);
      } else if (code === "add_ele" || code === "total_forward_energy") {
        const n = Number(val);
        if (!Number.isNaN(n)) out.energyKwh = (n > 100 ? n * 0.01 : n).toFixed(2);
      } else if (code === "phase_a" && typeof val === "string") {
        const ph = this._decodePhaseB64(val);
        if (ph) {
          if (!out.voltV) out.voltV = ph.voltV;
          if (!out.currentA) out.currentA = ph.currentA;
          if (!out.powerW) out.powerW = ph.powerW;
        }
      } else if (code === "temp_set" || code === "heating_temp") {
        out.targetTemp = normTemp(val);
        out.targetTempDp = dpId;
        const sc = (p.max_val && Number(p.max_val) > 65) ? 1 : (Math.abs(Number(rawDps[dpId] ?? val)) > 65 ? 1 : 0);
        out.targetTempScale = sc;
        if (p.min_val !== null && p.min_val !== undefined) out.targetTempMin = sc ? Number(p.min_val) / 10 : Number(p.min_val);
        if (p.max_val !== null && p.max_val !== undefined) out.targetTempMax = sc ? Number(p.max_val) / 10 : Number(p.max_val);
        out.targetTempStep = sc ? 0.5 : 1;
      } else if ((code === "mode" || code === "work_mode") && p.writable && p.type === "enum" && Array.isArray(p.options) && p.options.length > 0) {
        if (dev.device_type === "climate") {
          out.climateMode = String(val ?? "");
          out.climateModeDp = dpId;
          out.climateModes = p.options;
        }
      } else if (code === "control" || code === "mach_operate") {
        out.coverControlDp = dpId;
      } else if (code === "percent_control" || code === "percent_state" || code === "position") {
        const n = Number(val);
        if (!Number.isNaN(n)) out.coverPos = Math.max(0, Math.min(100, Math.round(n)));
        if (p.writable) out.coverPosDp = dpId;
      } else if (code === "lock_motor_state") {
        out.lockUnlocked = Boolean(val);
        if (p.writable && p.type === "bool" && !out.unlockDp) {
          out.unlockDp = dpId;
        }
      } else if (code === "closed_opened") {
        if (typeof val === "string") {
          const vl = val.toLowerCase();
          if (vl === "open" || vl === "opened") out.doorOpen = true;
          else if (vl === "closed" || vl === "close") out.doorOpen = false;
        } else if (typeof val === "boolean") {
          out.doorOpen = val;
        }
      } else if (code === "manual_lock") {
        if (p.type === "bool" && p.writable) {
          out.manualLockDp = dpId;
        }
      } else if (code === "automatic_lock") {
        if (p.type === "bool" && p.writable) {
          out.autoLockDp = dpId;
          out.autoLockVal = Boolean(val);
        }
      } else if (code === "alarm_switch") {
        if (p.type === "bool" && p.writable) {
          out.alarmSwitchDp = dpId;
          out.alarmSwitchVal = Boolean(val);
        }
      } else if (code === "unlock_app" || code === "remote_no_dp_key" || code === "unlock_ble") {
        if (p.type === "bool" && p.writable) {
          out.unlockDp = dpId;
        }
      } else if (code === "pm25") {
        const n = Number(val);
        if (!Number.isNaN(n)) out.pm25 = Math.round(n);
      } else if (code === "filter_life") {
        const n = Number(val);
        if (!Number.isNaN(n)) out.filterLife = Math.max(0, Math.min(100, Math.round(n)));
      } else if ((code === "switch" || code === "switch_1" || code === "switch_led" || code === "power") && typeof val === "boolean") {
        out.isOn = val;
      }
    }

    // Fallback to raw_dps for devices without parsed schema
    if (out.temp === null && ("va_temperature" in rawDps || "temp_current" in rawDps)) {
      out.temp = normTemp(rawDps["va_temperature"] ?? rawDps["temp_current"]);
    }
    if (out.hum === null && ("va_humidity" in rawDps || "humidity_value" in rawDps)) {
      out.hum = normHum(rawDps["va_humidity"] ?? rawDps["humidity_value"]);
    }
    if (out.batPct === null && ("battery_percentage" in rawDps || "battery" in rawDps)) {
      const n = Number(rawDps["battery_percentage"] ?? rawDps["battery"]);
      if (!Number.isNaN(n)) out.batPct = Math.max(0, Math.min(100, Math.round(n)));
    }
    if (out.batState === null && "battery_state" in rawDps) {
      out.batState = String(rawDps["battery_state"]).toLowerCase();
    }
    if (out.isOn === null && (dev.device_type === "switch" || dev.device_type === "light")) {
      if ("1" in rawDps && typeof rawDps["1"] === "boolean") out.isOn = rawDps["1"];
      else if ("20" in rawDps && typeof rawDps["20"] === "boolean") out.isOn = rawDps["20"];
      else if ("switch_1" in rawDps) out.isOn = Boolean(rawDps["switch_1"]);
      else if ("switch" in rawDps) out.isOn = Boolean(rawDps["switch"]);
    }

      // Fallback to raw_dps for cover position when schema is absent
      if (dev.device_type === "cover" && out.coverPos === null) {
        const rawPos = rawDps["percent_state"] ?? rawDps["3"] ?? rawDps["percent_control"] ?? rawDps["2"] ?? rawDps["position"];
        if (typeof rawPos === "number") {
          out.coverPos = Math.max(0, Math.min(100, Math.round(rawPos)));
        }
      }

      // Extract light brightness % (auto-detect v1 0-255 vs v2 0-1000)
    if (dev.device_type === "light") {
      const caps = dev.light_caps || {};
      const bDp = caps.bright_dp;
      if (bDp && rawDps[bDp] !== undefined) {
        const rawB = Number(rawDps[bDp]);
        const pSpec = parsed[bDp];
        const maxB = (pSpec && pSpec.max_val) ? Number(pSpec.max_val) : (bDp === "bright_value" || bDp === "2" ? 255 : 1000);
        if (!Number.isNaN(rawB) && maxB > 0) {
          out.brightPct = Math.max(1, Math.min(100, Math.round((rawB / maxB) * 100)));
        }
      }
    }

    // Extract all switch / power-strip / multi-gang channels
    if (dev.device_type === "switch") {
      out.gangs = this._extractSwitchGangs(dev, rawDps);
      if (out.gangs.length > 0) {
        out.isOn = out.gangs.some((g) => g.isOn);
      }
    }
    return out;
  }

  _extractSwitchGangs(dev, rawDps) {
    const parsed = dev.parsed_dps || {};
    const gangs = [];
    const seen = new Set();
    const gangCodeRe = /^(switch(_\d+|_usb\d*|_all)?|usb_switch\d*|power|relay_?\d*)$/i;

    const humanGangLabel = (code, rawName, dpId, totalHint) => {
      const c = String(code || "").toLowerCase();
      const n = String(rawName || "").trim();
      const isGeneric = !n || n.toLowerCase() === c || /^(switch|interrupteur|prise|relay)[\s_-]*\d*$/i.test(n);
      if (!isGeneric) return n;
      if (c.includes("usb")) {
        const m = c.match(/(\d+)$/);
        return m ? `Port USB ${m[1]}` : "Port USB";
      }
      if (c === "switch_all") return "Tout allumer / éteindre";
      const m = c.match(/(\d+)$/) || String(dpId).match(/^(\d+)$/);
      const num = m ? m[1] : "";
      const devLow = String(dev.name || "").toLowerCase();
      const base = (devLow.includes("prise") || devLow.includes("multiprise") || devLow.includes("multiple") || devLow.includes("duo")) ? "Prise" : "Interrupteur";
      return num ? `${base} ${num}` : base;
    };

    // 1. Schema-driven gang discovery (preserves user custom dpNames & USB channels)
    for (const [dpId, p] of Object.entries(parsed)) {
      const code = String(p.code || dpId).toLowerCase();
      if (p.type === "bool" && p.writable && gangCodeRe.test(code)) {
        seen.add(String(dpId));
        gangs.push({
          dpId: String(dpId),
          code,
          label: humanGangLabel(code, p.name, dpId),
          isOn: Boolean(p.value),
        });
      }
    }

    // 2. Fallback to raw_dps boolean keys ("1".."8", "switch_1".."switch_8", "switch_usb1"..)
    if (gangs.length === 0) {
      const candidates = [
        "1", "2", "3", "4", "5", "6", "7", "8",
        "switch", "switch_1", "switch_2", "switch_3", "switch_4", "switch_5", "switch_6", "switch_7", "switch_8",
        "switch_usb1", "switch_usb2", "switch_usb3", "switch_usb4", "usb_switch",
      ];
      for (const key of candidates) {
        if (key in rawDps && typeof rawDps[key] === "boolean" && !seen.has(key)) {
          seen.add(key);
          gangs.push({
            dpId: key,
            code: key,
            label: humanGangLabel(key, "", key),
            isOn: Boolean(rawDps[key]),
          });
        }
      }
    }

    // Sort numerically by dpId so Gang 1, 2, 3, 4, USB appear in natural order
    gangs.sort((a, b) => {
      const na = parseInt(a.dpId, 10);
      const nb = parseInt(b.dpId, 10);
      if (!Number.isNaN(na) && !Number.isNaN(nb)) return na - nb;
      return a.dpId.localeCompare(b.dpId);
    });

    // If only 1 gang and label is "Interrupteur 1" / "Prise 1", simplify cleanly to "Interrupteur"
    if (gangs.length === 1 && /^(Interrupteur|Prise) 1$/.test(gangs[0].label)) {
      gangs[0].label = "Interrupteur";
    }
    return gangs;
  }

  _renderHeaderSummary(dev, tel) {
    const chips = [];
    if (dev.device_type === "cover") {
      if (tel.coverPos !== null) {
        const lbl = tel.coverPos === 0 ? "Fermé" : (tel.coverPos === 100 ? "Ouvert" : `${tel.coverPos}%`);
        chips.push(`<span class="summary-chip chip-cover">🪟 ${lbl}</span>`);
      } else {
        chips.push(`<span class="summary-chip chip-cover">🪟 Volet</span>`);
      }
    }
    if (dev.device_type === "climate") {
      if (tel.isOn !== null) {
        chips.push(tel.isOn ? `<span class="summary-chip chip-on">● ON</span>` : `<span class="summary-chip chip-off">○ OFF</span>`);
      }
      if (tel.temp !== null && tel.targetTemp !== null) {
        chips.push(`<span class="summary-chip chip-climate">🌡️ ${tel.temp.toFixed(1)} °C → 🎯 ${tel.targetTemp.toFixed(1)} °C</span>`);
      } else if (tel.targetTemp !== null) {
        chips.push(`<span class="summary-chip chip-climate">🎯 ${tel.targetTemp.toFixed(1)} °C</span>`);
      } else if (tel.temp !== null) {
        chips.push(`<span class="summary-chip chip-temp">🌡️ ${tel.temp.toFixed(1)} °C</span>`);
      }
    } else {
      if (tel.temp !== null) {
        chips.push(`<span class="summary-chip chip-temp">🌡️ ${tel.temp.toFixed(1)} °C</span>`);
      }
      if (tel.hum !== null) {
        chips.push(`<span class="summary-chip chip-hum">💧 ${tel.hum.toFixed(1)} %</span>`);
      }
    }
    if (tel.pm25 !== null) {
      chips.push(`<span class="summary-chip chip-hum">💨 PM2.5: ${tel.pm25}</span>`);
    }
    if (tel.lockUnlocked !== null) {
      chips.push(tel.lockUnlocked
        ? `<span class="summary-chip chip-alert">🔓 Déverrouillée</span>`
        : `<span class="summary-chip chip-ok">🔒 Verrouillée</span>`);
    }
    if (tel.alarm !== null) {
      chips.push(tel.alarm
        ? `<span class="summary-chip chip-alert">🚨 Alerte ${this._escapeHtml(tel.alarmLabel || "")}</span>`
        : `<span class="summary-chip chip-ok">🟢 Normal</span>`);
    }
    if (tel.doorOpen !== null) {
      chips.push(tel.doorOpen
        ? `<span class="summary-chip chip-alert">🔓 Ouvert</span>`
        : `<span class="summary-chip chip-ok">🔒 Fermé</span>`);
    }
    if (tel.isOn !== null && (dev.device_type === "switch" || dev.device_type === "light")) {
      const pwr = tel.powerW ? ` · ${tel.powerW} W` : "";
      const br = (dev.device_type === "light" && tel.brightPct !== null) ? ` · ${tel.brightPct}%` : "";
      if (tel.gangs && tel.gangs.length > 1) {
        const onCount = tel.gangs.filter((g) => g.isOn).length;
        chips.push(onCount > 0
          ? `<span class="summary-chip chip-on">● ${onCount}/${tel.gangs.length} ON${pwr}</span>`
          : `<span class="summary-chip chip-off">○ 0/${tel.gangs.length} ON</span>`);
      } else {
        chips.push(tel.isOn
          ? `<span class="summary-chip chip-on">● ON${pwr}${br}</span>`
          : `<span class="summary-chip chip-off">○ OFF</span>`);
      }
    }
    if (tel.batState === "low" || (tel.batPct !== null && tel.batPct <= 20)) {
      chips.push(`<span class="summary-chip chip-alert">🪫 ${tel.batPct !== null ? `${tel.batPct}%` : "Faible"}</span>`);
    }
    if (!chips.length) return "";
    return `<div class="header-summary">${chips.join("")}</div>`;
  }

  _formatAccountBadge(brandName) {
    const raw = String(brandName || "Tuya");
    const low = raw.toLowerCase();
    if (low.includes("smart life")) return { label: "Smart Life", cls: "brand-smartlife" };
    if (low.includes("tuya")) return { label: "Tuya", cls: "brand-tuya" };
    if (low.includes("calex")) return { label: "Calex", cls: "brand-calex" };
    if (low.includes("konyks")) return { label: "Konyks", cls: "brand-konyks" };
    if (low.includes("lsc")) return { label: "LSC", cls: "brand-lsc" };
    if (low.includes("nedis")) return { label: "Nedis", cls: "brand-nedis" };
    if (low.includes("lidl")) return { label: "Lidl", cls: "brand-lidl" };
    if (low.includes("thank")) return { label: "Thank's", cls: "brand-thanks" };
    if (low.includes("avidsen")) return { label: "Avidsen", cls: "brand-avidsen" };
    if (low.includes("woox")) return { label: "Woox", cls: "brand-woox" };
    if (low.includes("denver")) return { label: "Denver", cls: "brand-denver" };
    if (low.includes("princess")) return { label: "Princess", cls: "brand-princess" };
    if (low.includes("klarstein")) return { label: "Klarstein", cls: "brand-klarstein" };
    return { label: raw.replace(/\s*\(.*?\)\s*/g, "").trim() || raw, cls: "" };
  }

  _renderDeviceCard(dev) {
    const rawDps = dev.raw_dps || {};
    const parsedDps = dev.parsed_dps || {};
    const isCardExpanded = this._expandedCards.has(dev.id);
    const isExpanded = this._expandedDps.has(dev.id);
    const acctBadge = this._formatAccountBadge(dev.brand_name);
    const tel = this._extractTelemetry(dev, rawDps);
    const headerSummaryHtml = this._renderHeaderSummary(dev, tel);

    // Default icon by type
    const fallbackIcons = {
      light: "💡",
      switch: "🔌",
      camera: "📹",
      sensor: "🌡️",
      security: "🛡️",
      climate: "❄️",
      cover: "🪟",
      pet: "🐱",
      irrigation: "💧",
      lock: "🔐",
      appliance: "🍳",
      ev: "🚗",
    };
    const typeIcon = fallbackIcons[dev.device_type] || "📱";

    return `
      <div class="device-card ${isCardExpanded ? "expanded" : ""}" data-device-id="${dev.id}">
        <!-- Device Top Header (Accordion Trigger) -->
        <div class="device-top" data-toggle-card="${dev.id}" role="button" aria-expanded="${isCardExpanded ? "true" : "false"}">
          <div class="product-img-box ${dev.icon_url ? "has-photo" : ""}">
            ${dev.icon_url ? `
              <img src="${this._escapeHtml(dev.icon_url)}" class="product-img" alt="${this._escapeHtml(dev.name)}" />
            ` : `
              <span class="product-fallback-icon">${typeIcon}</span>
            `}
          </div>
          <div class="device-meta">
            <div class="device-name" title="${this._escapeHtml(dev.name)}">${this._escapeHtml(dev.name)}</div>
            <div class="device-sub">
              <span class="brand-badge ${acctBadge.cls}" title="Compte : ${this._escapeHtml(dev.brand_name || acctBadge.label)}">${this._escapeHtml(acctBadge.label)}</span>
              <div class="status-dot ${dev.online ? "online" : "offline"}" title="${dev.online ? "En ligne" : "Hors ligne"}"></div>
              ${dev.lan_active ? `<span class="lan-badge" title="Mode LAN local actif via ${this._escapeHtml(dev.lan_method || 'LAN')} (${this._escapeHtml(dev.ip || '')})">⚡ LAN · ${this._escapeHtml(dev.ip || '')}</span>` : `<span class="cloud-badge" title="Connecté via Cloud Tuya">☁️ Cloud</span>`}
              ${dev.ota_current_version ? `<span class="fw-badge" title="Version firmware installée : ${this._escapeHtml(dev.ota_current_version)}">FW ${this._escapeHtml(dev.ota_current_version)}</span>` : ""}
              ${
                dev.ota_in_progress
                  ? `<span class="badge-maj-running" title="Mise à jour firmware en cours">${Number.isFinite(dev.ota_progress) && dev.ota_progress !== null && dev.ota_progress > 0 ? `🔥 MAJ ${dev.ota_progress}%` : "🔥 MAJ en cours…"}</span>`
                  : dev.ota_available
                  ? `<button class="badge-maj-fire btn-trigger-ota" data-dev-id="${dev.id}" data-mod-type="${dev.ota_module_type || 0}" data-ver="${this._escapeHtml(dev.ota_target_version || "")}" data-cur="${this._escapeHtml(dev.ota_current_version || "")}" title="Mise à jour firmware disponible (${this._escapeHtml(dev.ota_current_version || "?")} → ${this._escapeHtml(dev.ota_target_version || "?")}) — cliquer pour lancer">🔥 MAJ${dev.ota_target_version ? ` ${this._escapeHtml(dev.ota_target_version)}` : ""}</button>`
                  : ""
              }
            </div>
            ${
              dev.ota_in_progress
                ? `
                  <div class="ota-progress-wrap">
                    <div class="ota-progress-meta">
                      <span>⚡ Installation firmware${dev.ota_target_version ? ` → ${this._escapeHtml(dev.ota_target_version)}` : ""}…</span>
                      <span>${Number.isFinite(dev.ota_progress) && dev.ota_progress !== null && dev.ota_progress > 0 ? `${dev.ota_progress}%` : "En cours"}</span>
                    </div>
                    <div class="ota-progress-bar">
                      ${
                        Number.isFinite(dev.ota_progress) && dev.ota_progress !== null && dev.ota_progress > 0
                          ? `<div class="ota-progress-fill" style="width:${Math.min(100, Math.max(4, dev.ota_progress))}%"></div>`
                          : `<div class="ota-progress-fill indeterminate"></div>`
                      }
                    </div>
                  </div>
                `
                : ""
            }
            ${headerSummaryHtml}
          </div>
          <div class="card-chevron" title="${isCardExpanded ? "Replier" : "Déplier"}">▾</div>
        </div>

        ${isCardExpanded ? `
          <div class="device-details">
            <!-- Controls Box Tailored to Device Type -->
            <div class="controls-box">
              ${this._renderControlsByType(dev, rawDps, tel)}
            </div>

            <!-- DP Inspector Accordion -->
            <div class="dp-inspector">
              <div style="display: flex; align-items: center; gap: 6px;">
                <button class="dp-toggle-btn" data-toggle-dps="${dev.id}" style="flex: 1;">
                  <span>⚙️ Mode avancé · DPs (${Object.keys(parsedDps).length})</span>
                  <span>${isExpanded ? "▲ Masquer" : "▼ Déplier"}</span>
                </button>
                <button class="btn-action btn-copy-diag" data-dev-id="${dev.id}" title="Copier le JSON diagnostic anonymisé (sans secrets) dans le presse-papiers" style="font-size: 11px; padding: 5px 9px; white-space: nowrap;">
                  📋 Diagnostic
                </button>
              </div>

              ${isExpanded ? `
                <table class="dp-table">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Nom / Type</th>
                      <th>Valeur / Contrôle</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${Object.entries(parsedDps).map(([dpId, p]) => {
                      let controlHtml = "";
                      if (p.writable && p.type === "bool") {
                        controlHtml = `
                          <label class="toggle-switch" style="transform: scale(0.75); transform-origin: left center;">
                            <input type="checkbox" class="ctrl-dp-bool" data-dev-id="${dev.id}" data-dp="${dpId}" ${p.value ? "checked" : ""} />
                            <span class="slider-round"></span>
                          </label>
                        `;
                      } else if (p.writable && p.type === "enum" && p.options && p.options.length > 0) {
                        controlHtml = `
                          <select class="form-select ctrl-dp-enum" data-dev-id="${dev.id}" data-dp="${dpId}" style="padding: 2px 6px; font-size: 11px;">
                            ${p.options.map(opt => `<option value="${this._escapeHtml(opt)}" ${String(p.value) === String(opt) ? "selected" : ""}>${this._escapeHtml(opt)}</option>`).join("")}
                          </select>
                        `;
                      } else if (p.writable && p.type === "value" && p.min_val !== null && p.max_val !== null) {
                        controlHtml = `
                          <div style="display: flex; align-items: center; gap: 6px;">
                            <input type="range" min="${p.min_val}" max="${p.max_val}" step="${p.step || 1}" value="${p.value || 0}" class="range-slider ctrl-dp-value" data-dev-id="${dev.id}" data-dp="${dpId}" style="width: 80px;" />
                            <span style="font-size: 11px; font-weight: 600;">${this._escapeHtml(String(p.value))} ${p.unit || ""}</span>
                          </div>
                        `;
                      } else {
                        controlHtml = `<span style="font-weight: 600;">${this._escapeHtml(String(p.value))} ${p.unit || ""}</span>`;
                      }

                      return `
                        <tr>
                          <td class="dp-code">${dpId}</td>
                          <td>
                            <div style="font-size: 11px; font-weight: 500;">${this._escapeHtml(p.name || p.code || dpId)}</div>
                            <div style="font-size: 9px; color: #8b949e;">${this._escapeHtml(p.type)}${p.writable ? "" : " (lecture seule)"}</div>
                          </td>
                          <td>${controlHtml}</td>
                        </tr>
                      `;
                    }).join("")}
                  </tbody>
                </table>
                <div style="display: flex; justify-content: flex-end; gap: 6px; margin-top: 8px; flex-wrap: wrap;">
                  <button class="btn-action btn-copy-diag" data-dev-id="${dev.id}" style="font-size: 11px; padding: 4px 10px;">
                    📋 Copier diagnostic (anonymisé)
                  </button>
                  <button class="btn-action btn-export-device" data-dev-id="${dev.id}" style="font-size: 11px; padding: 4px 10px;">
                    📥 Exporter la fiche technique (JSON)
                  </button>
                </div>
              ` : ""}
            </div>
          </div>
        ` : ""}
      </div>
    `;
  }

  _renderControlsByType(dev, dps, tel = null) {
    const caps = dev.light_caps || {};
    const t = tel || this._extractTelemetry(dev, dps);

    // 1. LIGHT CONTROLS (v1 0-255 & v2 0-1000 aware + real HSV color + work_mode pills)
    if (dev.device_type === "light") {
      const parsed = dev.parsed_dps || {};
      const swCode = caps.switch_dp || ("20" in dps ? "20" : "1");
      const isOn = Boolean(dps[swCode]);
      const brightVal = t.brightPct !== null ? t.brightPct : 100;
      const tSpec = caps.temp_dp ? parsed[caps.temp_dp] : null;
      const maxT = (tSpec && tSpec.max_val) ? Number(tSpec.max_val) : (caps.temp_dp === "temp_value" || caps.temp_dp === "4" ? 255 : 1000);
      const rawTemp = caps.temp_dp && dps[caps.temp_dp] !== undefined ? Number(dps[caps.temp_dp]) : maxT / 2;
      const kelvin = Math.round(2700 + Math.max(0, Math.min(1, rawTemp / (maxT || 1000))) * (6500 - 2700));
      const currentHex = this._decodeTuyaHsvHex(caps.color_dp ? dps[caps.color_dp] : (dps["colour_data_v2"] || dps["colour_data"] || dps["24"] || dps["5"]));

      // Optional work_mode pills (Blanc / Couleur / Scène / Musique)
      let modePillsHtml = "";
      for (const [dpId, p] of Object.entries(parsed)) {
        if (String(p.code || "").toLowerCase() === "work_mode" && p.writable && Array.isArray(p.options) && p.options.length > 0) {
          modePillsHtml = `
            <div class="mode-group">
              <span class="mode-group-label">Mode d'éclairage</span>
              <div class="mode-pills">
                ${p.options.map((opt) => `
                  <button class="mode-pill ctrl-mode-pill ${String(p.value) === String(opt) ? "active" : ""}" data-dev-id="${dev.id}" data-dp="${dpId}" data-val="${this._escapeHtml(opt)}">${this._escapeHtml(this._translateEnumValue(opt))}</button>
                `).join("")}
              </div>
            </div>
          `;
          break;
        }
      }

      return `
        <div class="control-row">
          <span class="control-label">Alimentation</span>
          <label class="toggle-switch">
            <input type="checkbox" class="ctrl-light-power" data-dev-id="${dev.id}" ${isOn ? "checked" : ""} />
            <span class="slider-round"></span>
          </label>
        </div>

        ${caps.supports_brightness ? `
          <div class="control-row">
            <span class="control-label">Luminosité (${brightVal}%)</span>
            <input type="range" min="1" max="100" value="${brightVal}" class="range-slider ctrl-light-bright" data-dev-id="${dev.id}" />
          </div>
        ` : ""}

        ${caps.supports_color_temp ? `
          <div class="control-row">
            <span class="control-label">Chaleur (${kelvin}K)</span>
            <input type="range" min="2700" max="6500" value="${kelvin}" class="range-slider ctrl-light-temp" data-dev-id="${dev.id}" />
          </div>
        ` : ""}

        ${caps.supports_color ? `
          <div class="control-row">
            <span class="control-label">Couleur RVB</span>
            <input type="color" value="${currentHex}" class="color-picker ctrl-light-color" data-dev-id="${dev.id}" />
          </div>
        ` : ""}

        ${modePillsHtml}
      `;
    }

    // 1b. COVER / BLIND / GATE CONTROLS
    if (dev.device_type === "cover") {
      const ctrlDp = t.coverControlDp || ("1" in dps ? "1" : "control");
      const posDp = t.coverPosDp || ("2" in dps && typeof dps["2"] === "number" ? "2" : ("percent_control" in dps ? "percent_control" : null));
      const posVal = t.coverPos !== null ? t.coverPos : 50;

      return `
        <div class="cover-actions">
          <button class="cover-btn ctrl-cover-btn" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(ctrlDp)}" data-val="open">▲ Ouvrir</button>
          <button class="cover-btn stop-btn ctrl-cover-btn" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(ctrlDp)}" data-val="stop">⏹ Stop</button>
          <button class="cover-btn ctrl-cover-btn" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(ctrlDp)}" data-val="close">▼ Fermer</button>
        </div>
        ${posDp ? `
          <div class="control-row">
            <span class="control-label">Position (${posVal}%)</span>
            <input type="range" min="0" max="100" value="${posVal}" class="range-slider ctrl-dp-value" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(posDp)}" />
          </div>
        ` : ""}
      `;
    }

    // 1c. CLIMATE / HEATER / THERMOSTAT / TRV / AC CONTROLS
    if (dev.device_type === "climate") {
      const parsed = dev.parsed_dps || {};
      const swDp = Object.keys(parsed).find((k) => ["switch", "power", "switch_1"].includes(String(parsed[k].code || "").toLowerCase())) || ("1" in dps && typeof dps["1"] === "boolean" ? "1" : null);
      const isOn = swDp ? Boolean(dps[swDp] ?? parsed[swDp]?.value) : t.isOn;
      const targetVal = t.targetTemp !== null ? t.targetTemp : 20.0;
      const step = t.targetTempStep || 0.5;
      const mult = t.targetTempScale ? 10 : 1;
      const prevRaw = Math.round(Math.max(t.targetTempMin, targetVal - step) * mult);
      const nextRaw = Math.round(Math.min(t.targetTempMax, targetVal + step) * mult);

      const childLockDp = Object.keys(parsed).find((k) => String(parsed[k].code || "").toLowerCase() === "child_lock");

      return `
        ${swDp ? `
          <div class="control-row">
            <span class="control-label">Alimentation</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-dp-bool" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(swDp)}" ${isOn ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        ` : ""}

        ${t.targetTempDp ? `
          <div class="climate-stepper">
            <button class="step-btn ctrl-climate-step" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.targetTempDp)}" data-next-raw="${prevRaw}">−</button>
            <div class="step-display">
              <div class="step-target">${targetVal.toFixed(1)} °C</div>
              <div class="step-sub">${t.temp !== null ? `Ambiante : ${t.temp.toFixed(1)} °C` : "Consigne cible"}</div>
            </div>
            <button class="step-btn ctrl-climate-step" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.targetTempDp)}" data-next-raw="${nextRaw}">+</button>
          </div>
        ` : (t.temp !== null ? `
          <div class="sensor-hero-grid">
            <div class="sensor-kpi kpi-temp-comfort">
              <div class="kpi-top"><span>Température ambiante</span><span>🌡️</span></div>
              <div class="kpi-value">${t.temp.toFixed(1)} °C</div>
            </div>
          </div>
        ` : "")}

        ${t.climateModeDp && t.climateModes.length > 0 ? `
          <div class="mode-group">
            <span class="mode-group-label">Mode</span>
            <div class="mode-pills">
              ${t.climateModes.map((opt) => `
                <button class="mode-pill ctrl-mode-pill ${String(t.climateMode) === String(opt) ? "active" : ""}" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.climateModeDp)}" data-val="${this._escapeHtml(opt)}">${this._escapeHtml(this._translateEnumValue(opt))}</button>
              `).join("")}
            </div>
          </div>
        ` : ""}

        ${childLockDp ? `
          <div class="control-row">
            <span class="control-label">Sécurité enfant</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-dp-bool" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(childLockDp)}" ${parsed[childLockDp].value ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        ` : ""}
      `;
    }

    // 2. CAMERA CONTROLS
    if (dev.device_type === "camera") {
      const cc = dev.camera_caps || {};
      const hasPrivate = cc.private_dp || ("105" in dps) || ("basic_private" in dps);
      const hasMotion = cc.motion_dp || ("134" in dps) || ("motion_switch" in dps);
      const floodDp = cc.floodlight_dp || ("138" in dps ? "138" : ("floodlight_switch" in dps ? "floodlight_switch" : null));
      const sirenDp = cc.siren_dp || ("159" in dps ? "159" : ("siren_switch" in dps ? "siren_switch" : null));
      const recordDp = cc.record_dp || ("150" in dps ? "150" : ("record_switch" in dps ? "record_switch" : null));
      const decibelDp = cc.decibel_dp || ("139" in dps ? "139" : ("decibel_switch" in dps ? "decibel_switch" : null));
      const humanoidDp = cc.humanoid_dp || ("170" in dps ? "170" : ("humanoid_filter" in dps ? "humanoid_filter" : null));
      const batteryDp = cc.battery_dp || ("145" in dps ? "145" : ("wireless_electricity" in dps ? "wireless_electricity" : null));
      const sdStorageDp = cc.sd_storage_dp || ("109" in dps ? "109" : ("sd_storge" in dps ? "sd_storge" : null));
      const sdStatusDp = cc.sd_status_dp || ("110" in dps ? "110" : ("sd_status" in dps ? "sd_status" : null));

      const isPrivate = Boolean(dps["105"] || dps["basic_private"]);
      const motionActive = Boolean(dps["134"] || dps["motion_switch"]);
      const targetEntity = dev.linked_camera_entity_id || dev.camera_entity_id;
      const previewSrc = targetEntity ? `/api/camera_proxy/${targetEntity}?t=${Date.now()}` : (dev.icon_url || "");
      const imgClass = targetEntity ? "camera-img" : "camera-img is-fallback-icon";

      const batVal = batteryDp !== null ? dps[batteryDp] : null;
      let sdLabel = "";
      if (sdStatusDp && dps[sdStatusDp] !== undefined) {
        const st = Number(dps[sdStatusDp]);
        const sdMap = { 1: "OK", 2: "Erreur", 3: "Pleine", 4: "Formatage", 5: "Absente" };
        sdLabel = sdMap[st] || String(st);
      }
      if (sdStorageDp && typeof dps[sdStorageDp] === "string" && dps[sdStorageDp].includes("|")) {
        const parts = dps[sdStorageDp].split("|").map(Number);
        if (parts[0] > 0) {
          const totalGb = (parts[0] / 1024).toFixed(1);
          const freeGb = ((parts[2] || 0) / 1024).toFixed(1);
          sdLabel = `${sdLabel || "OK"} · ${freeGb}/${totalGb} Go libres`;
        }
      }

      const extraToggles = [
        floodDp ? { dp: floodDp, label: "💡 Projecteur", checked: Boolean(dps[floodDp]) } : null,
        sirenDp ? { dp: sirenDp, label: "🚨 Sirène", checked: Boolean(dps[sirenDp]) } : null,
        recordDp ? { dp: recordDp, label: "⏺️ Enregistrement SD", checked: Boolean(dps[recordDp]) } : null,
        decibelDp ? { dp: decibelDp, label: "🔊 Détection sonore", checked: Boolean(dps[decibelDp]) } : null,
        humanoidDp ? { dp: humanoidDp, label: "🚶 Filtre humain", checked: Boolean(dps[humanoidDp]) } : null,
      ].filter(Boolean);

      return `
        <div class="camera-preview-box">
          <img src="${this._escapeHtml(previewSrc)}" class="${imgClass}" alt="${this._escapeHtml(dev.name)}" data-fallback-src="${this._escapeHtml(dev.icon_url || "")}" />
          <button class="live-stream-btn" data-live-cam="${this._escapeHtml(dev.id)}">▶ FLUX DIRECT</button>
        </div>
        ${(batVal !== null && batVal !== undefined) || sdLabel ? `
          <div style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:8px; font-size:11px; color:#8b949e;">
            ${batVal !== null && batVal !== undefined ? `<span>🔋 Batterie : <b style="color:#f0f6fc;">${this._escapeHtml(String(batVal))}%</b></span>` : ""}
            ${sdLabel ? `<span>💾 Carte SD : <b style="color:#f0f6fc;">${this._escapeHtml(sdLabel)}</b></span>` : ""}
          </div>
        ` : ""}
        ${hasPrivate ? `
          <div class="control-row">
            <span class="control-label">Mode privé (veille)</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-cam-private" data-dev-id="${dev.id}" ${isPrivate ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        ` : ""}
        ${hasMotion ? `
          <div class="control-row">
            <span class="control-label">Alerte Mouvement</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-cam-motion" data-dev-id="${dev.id}" ${motionActive ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        ` : ""}
        ${extraToggles.map((t) => `
          <div class="control-row">
            <span class="control-label">${t.label}</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-dp-bool" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.dp)}" ${t.checked ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        `).join("")}
      `;
    }

    // 3. SWITCH / PLUG / MULTI-GANG / POWER STRIP CONTROLS
    if (dev.device_type === "switch") {
      const gangs = (t.gangs && t.gangs.length > 0)
        ? t.gangs
        : [{ dpId: ("1" in dps ? "1" : "switch"), label: "Interrupteur", isOn: Boolean(dps["1"] || dps["switch"] || dps["switch_1"]) }];

      // Use accurately parsed cur_power (DP 19, not DP 18 which is cur_current!)
      const powerW = t.powerW ?? (dps["cur_power"] !== undefined ? (dps["cur_power"] * 0.1).toFixed(1) : (dps["19"] !== undefined && typeof dps["19"] === "number" ? (dps["19"] * 0.1).toFixed(1) : null));
      const voltV = t.voltV ?? (dps["cur_voltage"] !== undefined ? (dps["cur_voltage"] * 0.1).toFixed(1) : (dps["20"] !== undefined && typeof dps["20"] === "number" ? (dps["20"] * 0.1).toFixed(1) : null));
      const currentA = t.currentA ?? (dps["cur_current"] !== undefined ? (dps["cur_current"] / 1000).toFixed(2) : (dps["18"] !== undefined && typeof dps["18"] === "number" ? (dps["18"] / 1000).toFixed(2) : null));
      const energyKwh = t.energyKwh ?? (dps["add_ele"] !== undefined ? (dps["add_ele"] * 0.01).toFixed(2) : (dps["17"] !== undefined && typeof dps["17"] === "number" ? (dps["17"] * 0.01).toFixed(2) : null));

      const gangRowsHtml = gangs.map((g) => `
        <div class="control-row">
          <span class="control-label">${this._escapeHtml(g.label)}</span>
          <label class="toggle-switch">
            <input type="checkbox" class="ctrl-dp-bool" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(g.dpId)}" ${g.isOn ? "checked" : ""} />
            <span class="slider-round"></span>
          </label>
        </div>
      `).join("");

      return `
        ${gangRowsHtml}

        ${powerW || voltV || currentA || energyKwh ? `
          <div class="metrics-grid">
            ${powerW ? `<div class="metric-item"><span class="metric-val">${powerW} W</span><span class="metric-lbl">Puissance</span></div>` : ""}
            ${voltV ? `<div class="metric-item"><span class="metric-val">${voltV} V</span><span class="metric-lbl">Tension</span></div>` : ""}
            ${currentA ? `<div class="metric-item"><span class="metric-val">${currentA} A</span><span class="metric-lbl">Courant</span></div>` : ""}
            ${energyKwh ? `<div class="metric-item"><span class="metric-val">${energyKwh} kWh</span><span class="metric-lbl">Consommation</span></div>` : ""}
          </div>
        ` : ""}
      `;
    }

    // 4. SENSORS, SECURITY & UNIVERSAL PRODUCTION WIDGETS
    // 3b. PET / SELF-CLEANING LITTER BOX CONTROLS (Amicura 65L / Cura / PetSafe SmartSpin / Tuya msp)
    if (dev.device_type === "pet") {
      const pc = dev.pet_caps || {};
      const parsedDps = dev.parsed_dps || {};
      const statusVal = pc.status_dp ? dps[pc.status_dp] : (dps["status"] ?? dps["24"]);
      const rawWeight = pc.weight_dp ? dps[pc.weight_dp] : (dps["cat_weight"] ?? dps["6"]);
      const weightKg = rawWeight !== undefined && rawWeight !== null
        ? (Number(rawWeight) > 500 ? (Number(rawWeight) / 1000).toFixed(2) : (Number(rawWeight) > 50 ? (Number(rawWeight) / 100).toFixed(2) : Number(rawWeight).toFixed(2)))
        : null;
      const visits = pc.visits_dp ? dps[pc.visits_dp] : (dps["excretion_times_day"] ?? dps["7"]);
      const duration = pc.duration_dp ? dps[pc.duration_dp] : (dps["excretion_time_day"] ?? dps["8"]);
      const statusLower = String(statusVal || "").toLowerCase();
      const historyVal = pc.history_dp ? dps[pc.history_dp] : null;
      const binFull = (pc.bin_full_dp ? Boolean(dps[pc.bin_full_dp]) : Boolean(dps["trash_status"] || dps["bin_full"] || dps["litter_full"]))
        || statusLower === "garbage_box_full" || statusLower === "garbage_full"
        || String(historyVal || "").toLowerCase() === "garbage_full";

      let cleanDp = pc.clean_dp || (dps["manual_clean"] !== undefined ? "manual_clean" : (dps["clean"] !== undefined ? "clean" : ("9" in dps ? "9" : null)));
      if (!cleanDp) {
        const enumCleanEntry = Object.entries(parsedDps).find(
          ([, p]) => p && p.writable && (p.code === "clean" || p.code === "manual_clean" || /cycle nettoyage|manual_clean/i.test(p.name || ""))
        );
        if (enumCleanEntry) cleanDp = enumCleanEntry[0];
      }
      const cleanParsed = cleanDp ? parsedDps[cleanDp] : null;
      const isEnumClean = pc.clean_type === "enum" || (cleanParsed && (cleanParsed.type === "enum" || (Array.isArray(cleanParsed.options) && cleanParsed.options.length > 0)));
      const cleanOpts = (pc.clean_options && pc.clean_options.length) ? pc.clean_options : ((cleanParsed && Array.isArray(cleanParsed.options)) ? cleanParsed.options : []);
      const cleanStartVal = pc.clean_start_val !== undefined && isEnumClean
        ? String(pc.clean_start_val)
        : (cleanOpts.find((o) => /clean|start|run|scoop|spin/i.test(o)) || "cleaning");
      const cleanPauseVal = pc.clean_pause_val !== undefined && isEnumClean
        ? (pc.clean_pause_val ? String(pc.clean_pause_val) : null)
        : (cleanOpts.find((o) => /pause/i.test(o)) || null);
      const cleanStopVal = pc.clean_stop_val !== undefined && isEnumClean
        ? String(pc.clean_stop_val)
        : (cleanOpts.find((o) => /standby|stop|idle|cancel|off/i.test(o)) || "standby");

      const emptyDp = pc.empty_dp || (dps["pour_sand"] !== undefined ? "pour_sand" : (dps["empty"] !== undefined ? "empty" : null));
      const levelDp = pc.level_dp || (dps["smooth_sand"] !== undefined ? "smooth_sand" : (dps["level"] !== undefined ? "level" : null));
      const autoCleanDp = pc.auto_clean_dp || (dps["auto_clean"] !== undefined ? "auto_clean" : (dps["4"] !== undefined ? "4" : null));
      const deoDp = pc.deodorize_dp || (dps["deodorization"] !== undefined ? "deodorization" : (dps["deodorize"] !== undefined ? "deodorize" : (dps["17"] !== undefined ? "17" : null)));
      const lockDp = pc.child_lock_dp || (dps["child_lock"] !== undefined ? "child_lock" : null);

      const curCleanRaw = cleanDp ? dps[cleanDp] : null;
      const curCleanStr = String(curCleanRaw || "").toLowerCase();
      const isCleaning = isEnumClean
        ? (curCleanStr === cleanStartVal.toLowerCase() || statusLower === "cleaning")
        : Boolean(curCleanRaw);
      const isPaused = isEnumClean && cleanPauseVal && (curCleanStr === cleanPauseVal.toLowerCase() || statusLower === "pause");

      let cleanButtonsHtml = "";
      if (cleanDp) {
        if (isEnumClean) {
          if (isCleaning) {
            cleanButtonsHtml = `
              ${cleanPauseVal ? `<button class="btn-action btn-pet-action" data-dev-id="${dev.id}" data-dp="${cleanDp}" data-enum-val="${this._escapeHtml(cleanPauseVal)}">⏸️ Pause</button>` : ""}
              <button class="btn-action primary btn-pet-action" data-dev-id="${dev.id}" data-dp="${cleanDp}" data-enum-val="${this._escapeHtml(cleanStopVal)}">⏹️ Stopper</button>
            `;
          } else if (isPaused) {
            cleanButtonsHtml = `
              <button class="btn-action primary btn-pet-action" data-dev-id="${dev.id}" data-dp="${cleanDp}" data-enum-val="${this._escapeHtml(cleanStartVal)}">▶️ Reprendre</button>
              <button class="btn-action btn-pet-action" data-dev-id="${dev.id}" data-dp="${cleanDp}" data-enum-val="${this._escapeHtml(cleanStopVal)}">⏹️ Stopper</button>
            `;
          } else {
            cleanButtonsHtml = `<button class="btn-action primary btn-pet-action" data-dev-id="${dev.id}" data-dp="${cleanDp}" data-enum-val="${this._escapeHtml(cleanStartVal)}">🧹 Nettoyer</button>`;
          }
        } else {
          cleanButtonsHtml = `<button class="btn-action primary btn-pet-action" data-dev-id="${dev.id}" data-dp="${cleanDp}" data-next="${isCleaning ? "false" : "true"}">${isCleaning ? "⏹️ Stopper nettoyage" : "🧹 Nettoyer"}</button>`;
        }
      }

      return `
        <div class="control-row" style="margin-bottom: 8px;">
          <span class="control-label">Statut : <b>${this._escapeHtml(statusVal !== undefined ? String(statusVal) : "En veille")}</b></span>
          ${binFull ? `<span style="color:#f85149;font-size:11px;font-weight:700;">⚠️ Bac plein</span>` : `<span style="color:#3fb950;font-size:11px;">✓ Bac OK</span>`}
        </div>

        <div class="metrics-grid" style="margin-bottom: 10px;">
          ${weightKg !== null ? `<div class="metric-item"><span class="metric-val">${weightKg} kg</span><span class="metric-lbl">Poids chat</span></div>` : ""}
          ${visits !== undefined && visits !== null ? `<div class="metric-item"><span class="metric-val">${visits}</span><span class="metric-lbl">Passages</span></div>` : ""}
          ${duration !== undefined && duration !== null ? `<div class="metric-item"><span class="metric-val">${duration} s</span><span class="metric-lbl">Durée</span></div>` : ""}
          ${historyVal ? `<div class="metric-item"><span class="metric-val" style="font-size:12px;">${this._escapeHtml(String(historyVal))}</span><span class="metric-lbl">Dernier cycle</span></div>` : ""}
        </div>

        <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:10px;">
          ${cleanButtonsHtml}
          ${emptyDp ? `<button class="btn-action btn-pet-action" data-dev-id="${dev.id}" data-dp="${emptyDp}" data-next="true">🗑️ Vider</button>` : ""}
          ${levelDp ? `<button class="btn-action btn-pet-action" data-dev-id="${dev.id}" data-dp="${levelDp}" data-next="true">✨ Lisser</button>` : ""}
        </div>

        ${autoCleanDp ? `
          <div class="control-row">
            <span class="control-label">Nettoyage automatique</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-pet-toggle" data-dev-id="${dev.id}" data-dp="${autoCleanDp}" ${dps[autoCleanDp] ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        ` : ""}

        ${deoDp ? `
          <div class="control-row">
            <span class="control-label">Désodorisation / UV</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-pet-toggle" data-dev-id="${dev.id}" data-dp="${deoDp}" ${dps[deoDp] ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        ` : ""}

        ${lockDp ? `
          <div class="control-row">
            <span class="control-label">Verrouillage enfant</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-pet-toggle" data-dev-id="${dev.id}" data-dp="${lockDp}" ${dps[lockDp] ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        ` : ""}
      `;
    }

    // 3c. IRRIGATION / APPLIANCE / EV CONTROLS
    if (dev.device_type === "irrigation" || dev.device_type === "appliance" || dev.device_type === "ev") {
      const switchDp = dps["switch"] !== undefined ? "switch" : (dps["switch_1"] !== undefined ? "switch_1" : (dps["charge_switch"] !== undefined ? "charge_switch" : (dps["1"] !== undefined ? "1" : null)));
      const isOn = switchDp ? Boolean(dps[switchDp]) : false;
      const label = dev.device_type === "irrigation" ? "Vanne d'arrosage" : (dev.device_type === "ev" ? "Charge EV" : "Alimentation");
      const flow = dps["flow_rate"];
      const waterTotal = dps["water_total"] ?? dps["total_water"];
      const energyOnce = dps["energy_once"] !== undefined ? (Number(dps["energy_once"]) * 0.01).toFixed(2) : null;
      const chargeCur = dps["charge_cur_set"];
      const hoodLight = dps["hood_light"] !== undefined ? "hood_light" : (dps["light"] !== undefined ? "light" : null);

      return `
        ${switchDp ? `
          <div class="control-row">
            <span class="control-label">${label}</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-pet-toggle" data-dev-id="${dev.id}" data-dp="${switchDp}" ${isOn ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        ` : ""}
        ${hoodLight ? `
          <div class="control-row">
            <span class="control-label">Éclairage</span>
            <label class="toggle-switch">
              <input type="checkbox" class="ctrl-pet-toggle" data-dev-id="${dev.id}" data-dp="${hoodLight}" ${dps[hoodLight] ? "checked" : ""} />
              <span class="slider-round"></span>
            </label>
          </div>
        ` : ""}
        <div class="metrics-grid">
          ${flow !== undefined ? `<div class="metric-item"><span class="metric-val">${flow} L/m</span><span class="metric-lbl">Débit</span></div>` : ""}
          ${waterTotal !== undefined ? `<div class="metric-item"><span class="metric-val">${waterTotal} L</span><span class="metric-lbl">Total eau</span></div>` : ""}
          ${energyOnce !== null ? `<div class="metric-item"><span class="metric-val">${energyOnce} kWh</span><span class="metric-lbl">Session</span></div>` : ""}
          ${chargeCur !== undefined ? `<div class="metric-item"><span class="metric-val">${chargeCur} A</span><span class="metric-lbl">Courant</span></div>` : ""}
        </div>
      `;
    }

    const blocks = [];

    // Security / Detector status banners
    if (t.alarm !== null) {
      blocks.push(
        t.alarm
          ? `<div class="status-banner alert"><span>🚨 Alerte ${this._escapeHtml(t.alarmLabel || "Détectée")} !</span><span>ACTIF</span></div>`
          : `<div class="status-banner ok"><span>🛡️ ${this._escapeHtml(t.alarmLabel || "Détecteur")} : Normal</span><span>RAS</span></div>`
      );
    }
    if (t.doorOpen !== null) {
      blocks.push(
        t.doorOpen
          ? `<div class="status-banner alert"><span>🔓 Ouverture détectée</span><span>OUVERT</span></div>`
          : `<div class="status-banner ok"><span>🔒 Contact porte / fenêtre</span><span>FERMÉ</span></div>`
      );
    }
    if (t.motion !== null) {
      blocks.push(
        t.motion
          ? `<div class="status-banner alert"><span>🏃 Mouvement détecté</span><span>PRÉSENCE</span></div>`
          : `<div class="status-banner ok"><span>👁️ Capteur de mouvement</span><span>AUCUN</span></div>`
      );
    }

    // Smart Lock status + safe confirmation lock/unlock & toggles (Konyks jtmspro / Tuya ms)
    if (t.lockUnlocked !== null) {
      blocks.push(
        t.lockUnlocked
          ? `<div class="status-banner alert"><span>🔓 Serrure déverrouillée</span><span>OUVERTE</span></div>`
          : `<div class="status-banner ok"><span>🔒 Serrure verrouillée</span><span>SÉCURISÉE</span></div>`
      );
    }
    if (t.manualLockDp && t.unlockDp) {
      blocks.push(`
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          <button class="lock-unlock-btn ctrl-lock-unlock" style="flex:1;" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.unlockDp)}">🔓 Déverrouiller</button>
          <button class="btn-action ctrl-lock-action" style="flex:1;" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.manualLockDp)}" data-val="true" data-label="verrouiller">🔒 Verrouiller</button>
        </div>
      `);
    } else if (t.manualLockDp) {
      blocks.push(`
        <div style="display:flex; flex-direction:column; gap:6px;">
          <button class="btn-action ctrl-lock-action" style="width:100%;" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.manualLockDp)}" data-val="true" data-label="verrouiller">🔒 Verrouiller la serrure</button>
          <div style="font-size:11px; color:var(--text-secondary,#8b949e); text-align:center;">
            🔐 Déverrouillage distant protégé par clé dynamique Tuya (utiliser l'app Konyks)
          </div>
        </div>
      `);
    } else if (t.unlockDp) {
      blocks.push(`<button class="lock-unlock-btn ctrl-lock-unlock" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.unlockDp)}">🔓 Déverrouiller à distance (confirmation)</button>`);
    }
    if (t.autoLockDp) {
      blocks.push(`
        <div class="control-row">
          <span class="control-label">Verrouillage automatique</span>
          <label class="toggle-switch">
            <input type="checkbox" class="ctrl-pet-toggle" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.autoLockDp)}" ${t.autoLockVal ? "checked" : ""} />
            <span class="slider-round"></span>
          </label>
        </div>
      `);
    }
    if (t.alarmSwitchDp) {
      blocks.push(`
        <div class="control-row">
          <span class="control-label">Alarme serrure</span>
          <label class="toggle-switch">
            <input type="checkbox" class="ctrl-pet-toggle" data-dev-id="${dev.id}" data-dp="${this._escapeHtml(t.alarmSwitchDp)}" ${t.alarmSwitchVal ? "checked" : ""} />
            <span class="slider-round"></span>
          </label>
        </div>
      `);
    }

    // Rich Hero KPI Grid (Temperature, Humidity, Battery, PM2.5, Filter, Pool/Air/Radar)
    const kpis = [];
    if (dps["ph"] !== undefined) {
      const phVal = Number(dps["ph"]) > 20 ? (Number(dps["ph"]) / 100).toFixed(2) : Number(dps["ph"]).toFixed(2);
      kpis.push(`<div class="sensor-kpi"><div class="kpi-top"><span>pH Eau</span><span>🧪</span></div><div class="kpi-value">${phVal}</div></div>`);
    }
    if (dps["orp"] !== undefined) {
      kpis.push(`<div class="sensor-kpi"><div class="kpi-top"><span>ORP</span><span>⚡</span></div><div class="kpi-value">${dps["orp"]} mV</div></div>`);
    }
    if (dps["tds"] !== undefined) {
      kpis.push(`<div class="sensor-kpi"><div class="kpi-top"><span>TDS</span><span>💧</span></div><div class="kpi-value">${dps["tds"]} ppm</div></div>`);
    }
    if (dps["co2_value"] !== undefined || dps["co2"] !== undefined) {
      const co2v = dps["co2_value"] ?? dps["co2"];
      kpis.push(`<div class="sensor-kpi"><div class="kpi-top"><span>CO2</span><span>🌬️</span></div><div class="kpi-value">${co2v} ppm</div></div>`);
    }
    if (dps["target_dis_closest"] !== undefined) {
      const distV = Number(dps["target_dis_closest"]) > 20 ? (Number(dps["target_dis_closest"]) / 100).toFixed(2) : dps["target_dis_closest"];
      kpis.push(`<div class="sensor-kpi"><div class="kpi-top"><span>Distance radar</span><span>📡</span></div><div class="kpi-value">${distV} m</div></div>`);
    }
    if (t.temp !== null) {
      const tempCls = t.temp < 17 ? "kpi-temp-cold" : (t.temp <= 23 ? "kpi-temp-comfort" : (t.temp <= 27 ? "kpi-temp-warm" : "kpi-temp-hot"));
      const tempEmoji = t.temp < 17 ? "❄️" : (t.temp <= 23 ? "🌡️" : (t.temp <= 27 ? "☀️" : "🔥"));
      const tempPct = Math.max(0, Math.min(100, Math.round(((t.temp - 5) / 35) * 100)));
      const tempColor = t.temp < 17 ? "#38bdf8" : (t.temp <= 23 ? "#10b981" : (t.temp <= 27 ? "#f59e0b" : "#ef4444"));
      kpis.push(`
        <div class="sensor-kpi ${tempCls}">
          <div class="kpi-top"><span>Température</span><span>${tempEmoji}</span></div>
          <div class="kpi-value">${t.temp.toFixed(1)} °C</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" style="width:${tempPct}%;background:${tempColor};"></div></div>
        </div>
      `);
    }
    if (t.hum !== null) {
      const humPct = Math.max(0, Math.min(100, Math.round(t.hum)));
      kpis.push(`
        <div class="sensor-kpi kpi-hum">
          <div class="kpi-top"><span>Humidité</span><span>💧</span></div>
          <div class="kpi-value">${t.hum.toFixed(1)} %</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" style="width:${humPct}%;background:#38bdf8;"></div></div>
        </div>
      `);
    }
    if (t.batPct !== null || t.batState !== null) {
      let batLabel = "";
      let batBar = 100;
      let batCls = "kpi-bat-high";
      let batColor = "#10b981";
      let batIcon = "🔋";
      if (t.batPct !== null) {
        batLabel = `${t.batPct} %`;
        batBar = t.batPct;
        if (t.batPct <= 20) { batCls = "kpi-bat-low"; batColor = "#ef4444"; batIcon = "🪫"; }
        else if (t.batPct <= 50) { batCls = "kpi-bat-mid"; batColor = "#f59e0b"; }
      } else {
        const st = t.batState;
        if (st === "high" || st === "full") { batLabel = "Élevée"; batBar = 100; batCls = "kpi-bat-high"; batColor = "#10b981"; }
        else if (st === "middle" || st === "mid" || st === "medium") { batLabel = "Moyenne"; batBar = 55; batCls = "kpi-bat-mid"; batColor = "#f59e0b"; }
        else if (st === "low") { batLabel = "Faible"; batBar = 18; batCls = "kpi-bat-low"; batColor = "#ef4444"; batIcon = "🪫"; }
        else { batLabel = st.charAt(0).toUpperCase() + st.slice(1); batBar = 70; }
      }
      kpis.push(`
        <div class="sensor-kpi ${batCls}">
          <div class="kpi-top"><span>Batterie</span><span>${batIcon}</span></div>
          <div class="kpi-value ${t.batPct === null ? "kpi-sm" : ""}">${this._escapeHtml(batLabel)}</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" style="width:${batBar}%;background:${batColor};"></div></div>
        </div>
      `);
    }

    if (t.pm25 !== null) {
      const pmCls = t.pm25 <= 25 ? "kpi-temp-comfort" : (t.pm25 <= 50 ? "kpi-temp-warm" : "kpi-temp-hot");
      kpis.push(`
        <div class="sensor-kpi ${pmCls}">
          <div class="kpi-top"><span>Air PM2.5</span><span>💨</span></div>
          <div class="kpi-value">${t.pm25} <span style="font-size:12px;font-weight:600;color:#94a3b8;">µg/m³</span></div>
        </div>
      `);
    }
    if (t.filterLife !== null) {
      kpis.push(`
        <div class="sensor-kpi ${t.filterLife > 25 ? "kpi-bat-high" : "kpi-bat-low"}">
          <div class="kpi-top"><span>Filtre</span><span>🫧</span></div>
          <div class="kpi-value">${t.filterLife} %</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" style="width:${t.filterLife}%;background:${t.filterLife > 25 ? "#10b981" : "#ef4444"};"></div></div>
        </div>
      `);
    }

    if (kpis.length) {
      blocks.push(`<div class="sensor-hero-grid">${kpis.join("")}</div>`);
    }

    // Universal interactive controls (writable enums as clickable pills + writable bools + readable metrics)
    {
      const parsed = dev.parsed_dps || {};
      const quickControls = [];
      const quickEnums = [];
      const quickMetrics = [];

      for (const [dpId, p] of Object.entries(parsed)) {
        const code = String(p.code || "").toLowerCase();
        if (["unlock_ble", "remote_no_dp_key", "temp_unit_convert"].includes(code)) continue;
        if (p.writable && p.type === "enum" && Array.isArray(p.options) && p.options.length > 0 && p.options.length <= 8 && quickEnums.length < 2) {
          quickEnums.push(`
            <div class="mode-group">
              <span class="mode-group-label">${this._escapeHtml(p.name || p.code || dpId)}</span>
              <div class="mode-pills">
                ${p.options.map((opt) => `
                  <button class="mode-pill ctrl-mode-pill ${String(p.value) === String(opt) ? "active" : ""}" data-dev-id="${dev.id}" data-dp="${dpId}" data-val="${this._escapeHtml(opt)}">${this._escapeHtml(this._translateEnumValue(opt))}</button>
                `).join("")}
              </div>
            </div>
          `);
        } else if (!blocks.length && p.writable && p.type === "bool" && quickControls.length < 4) {
          quickControls.push(`
            <div class="control-row">
              <span class="control-label">${this._escapeHtml(p.name || p.code || dpId)}</span>
              <label class="toggle-switch">
                <input type="checkbox" class="ctrl-dp-bool" data-dev-id="${dev.id}" data-dp="${dpId}" ${p.value ? "checked" : ""} />
                <span class="slider-round"></span>
              </label>
            </div>
          `);
        } else if (!blocks.length && !p.writable && p.value !== null && p.value !== undefined && quickMetrics.length < 4) {
          const valStr = this._translateEnumValue(p.value);
          quickMetrics.push(`
            <div class="sensor-kpi">
              <div class="kpi-top"><span>${this._escapeHtml(p.name || p.code || dpId)}</span></div>
              <div class="kpi-value kpi-sm">${this._escapeHtml(String(valStr))}${p.unit ? " " + this._escapeHtml(p.unit) : ""}</div>
            </div>
          `);
        }
      }
      if (quickControls.length) blocks.push(quickControls.join(""));
      if (quickEnums.length) blocks.push(quickEnums.join(""));
      if (quickMetrics.length) blocks.push(`<div class="sensor-hero-grid">${quickMetrics.join("")}</div>`);
    }

    if (!blocks.length) {
      return `
        <div class="status-banner ${dev.online ? "ok" : "alert"}">
          <span>${dev.online ? "🟢 Appareil connecté" : "🔴 Appareil hors ligne"}</span>
          <span>${dev.online ? "PRÊT" : "HORS LIGNE"}</span>
        </div>
      `;
    }

    return blocks.join("");
  }

  _renderSettingsTab(accounts, profiles) {
    const devices = this._dashboardData.devices || [];

    return `
      <!-- Section 1: Connected Accounts -->
      <div class="glass-panel settings-section">
        <div class="section-title">
          <span>☁️</span> Comptes & Marques Connectés (${accounts.length})
        </div>

        ${accounts.length === 0 ? `
          <p style="color: #8b949e;">Aucun compte configuré. Ajoutez votre premier compte ci-dessous.</p>
        ` : accounts.map((acc) => `
          <div class="account-card">
            <div>
              <div style="font-weight: 700; font-size: 15px; color: #f0f6fc;">${this._escapeHtml(acc.title)}</div>
              <div style="font-size: 12px; color: #8b949e; margin-top: 4px;">
                Mode: <b>${this._escapeHtml(acc.mode)}</b> | Appareils actifs: <b>${acc.device_count}</b>
              </div>
            </div>
            <div style="display: flex; gap: 8px;">
              <button class="btn-action btn-sync-account" data-entry-id="${acc.entry_id}">🔄 Synchroniser</button>
              <button class="btn-action danger btn-remove-account" data-entry-id="${acc.entry_id}">🗑️ Supprimer</button>
            </div>
          </div>
        `).join("")}
      </div>

      <!-- Section 2: Add New Account Form -->
      <div class="glass-panel settings-section">
        <div class="section-title">
          <span>➕</span> Ajouter un Compte Mobile (Thank's, Tuya, Smart Life, Lidl...)
        </div>

        <form id="form-add-account">
          <div class="form-grid">
            <div class="form-group">
              <label class="form-label">Marque / Écosystème</label>
              <select class="form-select" id="new-account-brand">
                ${profiles.map((p) => `
                  <option value="${p.key}">${p.name}</option>
                `).join("")}
              </select>
            </div>

            <div class="form-group">
              <label class="form-label">Email / Identifiant</label>
              <input type="text" class="form-input" id="new-account-user" placeholder="ex: mon-email@domaine.com" required />
            </div>

            <div class="form-group">
              <label class="form-label">Mot de passe</label>
              <input type="password" class="form-input" id="new-account-pass" placeholder="Mot de passe de l'application" required />
            </div>

            <div class="form-group">
              <label class="form-label">Indicatif Pays (ex: 33 pour France)</label>
              <input type="text" class="form-input" id="new-account-cc" value="33" />
            </div>
          </div>

          <button type="submit" class="btn-action primary" style="padding: 10px 20px;">
            ${this._isAddingAccount ? "Connexion en cours..." : "🚀 Connecter le compte"}
          </button>
        </form>
      </div>

      <!-- Section 3: Device Management Table -->
      <div class="glass-panel settings-section">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px;">
          <div class="section-title" style="margin-bottom: 0;">
            <span>🛠️</span> Gestion & Personnalisation des Appareils
          </div>
          <div style="display: flex; gap: 8px; flex-wrap: wrap;">
            <button class="btn-action" id="btn-check-ota">
              ⬆️ Vérifier MAJ firmware
            </button>
            <button class="btn-action" id="btn-scan-lan">
              ${this._isScanning ? "📡 Scan en cours..." : "📡 Scanner le réseau local LAN"}
            </button>
          </div>
        </div>

        <div style="overflow-x: auto;">
          <table class="device-manage-table">
            <thead>
              <tr>
                <th>Appareil</th>
                <th>Nom personnalisé</th>
                <th>Type forcé</th>
                <th>IP LAN (Locale)</th>
                <th>Flux RTSP / Caméra HA</th>
                <th>Clé locale (AES)</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${devices.map((dev) => `
                <tr data-manage-id="${dev.id}">
                  <td>
                    <div style="font-weight: 700; color: #f0f6fc;">${this._escapeHtml(dev.name)}</div>
                    <div style="font-size: 11px; color: #8b949e;">ID: ${dev.id}</div>
                  </td>
                  <td>
                    <input type="text" class="form-input input-custom-name" style="width: 130px;" value="${this._escapeHtml(dev.name)}" />
                  </td>
                  <td>
                    <select class="form-select select-forced-type" style="width: 120px;">
                      <option value="" ${dev.device_type === "" ? "selected" : ""}>Automatique</option>
                      <option value="light" ${dev.device_type === "light" ? "selected" : ""}>Éclairage</option>
                      <option value="switch" ${dev.device_type === "switch" ? "selected" : ""}>Prise / Switch</option>
                      <option value="camera" ${dev.device_type === "camera" ? "selected" : ""}>Caméra</option>
                      <option value="sensor" ${dev.device_type === "sensor" ? "selected" : ""}>Capteur</option>
                      <option value="security" ${dev.device_type === "security" ? "selected" : ""}>Sécurité</option>
                      <option value="climate" ${dev.device_type === "climate" ? "selected" : ""}>Climatisation</option>
                      <option value="cover" ${dev.device_type === "cover" ? "selected" : ""}>Volet</option>
                      <option value="pet" ${dev.device_type === "pet" ? "selected" : ""}>Animalerie / Litière</option>
                      <option value="irrigation" ${dev.device_type === "irrigation" ? "selected" : ""}>Arrosage</option>
                      <option value="lock" ${dev.device_type === "lock" ? "selected" : ""}>Serrure</option>
                      <option value="appliance" ${dev.device_type === "appliance" ? "selected" : ""}>Électroménager / TV</option>
                      <option value="ev" ${dev.device_type === "ev" ? "selected" : ""}>Véhicule / Borne EV</option>
                    </select>
                  </td>
                  <td>
                    <input type="text" class="form-input input-ip" style="width: 105px;" value="${this._escapeHtml(dev.ip || "")}" placeholder="192.168.1.X" />
                    ${dev.wan_ip ? `<div style="font-size: 10px; color: #8b949e;" title="IP Publique WAN box">WAN: ${this._escapeHtml(dev.wan_ip)}</div>` : ""}
                  </td>
                  <td>
                    <input type="text" class="form-input input-rtsp" style="width: 130px;" value="${this._escapeHtml(dev.rtsp_url || dev.linked_camera_entity_id || "")}" placeholder="rtsp:// ou camera.xxx" />
                  </td>
                  <td>
                    <span style="font-family: monospace; font-size: 11px; color: #8b949e;">${this._escapeHtml(dev.masked_local_key || (dev.has_local_key ? "••••" : "Non extraite"))}</span>
                  </td>
                  <td>
                    <button class="btn-action btn-save-device-meta" data-dev-id="${dev.id}">💾 Sauvegarder</button>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  _bindEvents() {
    const root = this.shadowRoot;

    // Mobile HA sidebar toggle
    const menuBtn = root.querySelector("#btn-ha-menu");
    if (menuBtn) {
      menuBtn.onclick = () => {
        this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
      };
    }

    // Device Card Accordion Toggle
    root.querySelectorAll("[data-toggle-card]").forEach((hdr) => {
      hdr.onclick = (ev) => {
        if (ev && ev.target && ev.target.closest && ev.target.closest(".btn-trigger-ota")) {
          return;
        }
        const devId = hdr.dataset.toggleCard;
        if (this._expandedCards.has(devId)) {
          this._expandedCards.delete(devId);
        } else {
          this._expandedCards.add(devId);
        }
        this.render();
      };
    });

    // Safe camera image fallback without inline onerror attribute
    root.querySelectorAll("img.camera-img[data-fallback-src]").forEach((img) => {
      img.addEventListener("error", () => {
        const fb = img.getAttribute("data-fallback-src");
        img.classList.add("is-fallback-icon");
        if (fb && img.getAttribute("src") !== fb) {
          img.setAttribute("src", fb);
        }
      }, { once: true });
    });

    // Tab Navigation
    const tabDevices = root.querySelector("#tab-devices");
    const tabSettings = root.querySelector("#tab-settings");
    if (tabDevices) {
      tabDevices.onclick = () => {
        this._activeTab = "devices";
        this.render();
      };
    }
    if (tabSettings) {
      tabSettings.onclick = () => {
        this._activeTab = "settings";
        this.render();
      };
    }

    // Stats Online / Offline Filter Toggles
    const filterOnline = root.querySelector("#stat-filter-online");
    if (filterOnline) {
      filterOnline.onclick = () => {
        this._showOnline = !this._showOnline;
        this.render();
      };
    }

    const filterOffline = root.querySelector("#stat-filter-offline");
    if (filterOffline) {
      filterOffline.onclick = () => {
        this._showOffline = !this._showOffline;
        this.render();
      };
    }

    const filterTotal = root.querySelector("#stat-filter-total");
    if (filterTotal) {
      filterTotal.onclick = () => {
        this._showOnline = true;
        this._showOffline = true;
        this._selectedCategory = "all";
        this._selectedRoom = "all";
        this.render();
      };
    }

    // Room Filter Select
    const roomSelect = root.querySelector("#select-room-filter");
    if (roomSelect) {
      roomSelect.onchange = (e) => {
        this._selectedRoom = e.target.value;
        this.render();
      };
    }

    // Category Filter Pills
    root.querySelectorAll(".pill").forEach((pill) => {
      pill.onclick = () => {
        this._selectedCategory = pill.dataset.cat;
        this.render();
      };
    });

    // Search Input
    const searchInput = root.querySelector("#search-devices");
    if (searchInput) {
      searchInput.oninput = (e) => {
        this._searchQuery = e.target.value;
        const container = root.querySelector("#devices-container");
        if (container) {
          const filtered = this._filterDevices(this._dashboardData.devices || []);
          container.innerHTML = this._renderGroupedDevices(filtered);
          this._bindDynamicControls();
        }
      };
    }

    this._bindDynamicControls();

    // Settings Tab Handlers
    const formAdd = root.querySelector("#form-add-account");
    if (formAdd) {
      formAdd.onsubmit = (e) => {
        e.preventDefault();
        const brand = root.querySelector("#new-account-brand").value;
        const user = root.querySelector("#new-account-user").value;
        const pass = root.querySelector("#new-account-pass").value;
        const cc = root.querySelector("#new-account-cc").value;
        this._addAccount(brand, user, pass, cc);
      };
    }

    // Scan LAN & Check OTA buttons
    const btnScan = root.querySelector("#btn-scan-lan");
    if (btnScan) {
      btnScan.onclick = () => this._scanLan();
    }
    const runCheckOta = async () => {
      this._showToast("🔍 Vérification des mises à jour firmware Tuya…");
      try {
        const res = await this._hass.callWS({ type: "domolink_tuya_oem/check_ota" });
        await this._fetchDashboard(true);
        const found = Number((res && res.updates_found) || 0);
        this._showToast(
          found > 0
            ? `🔥 ${found} mise(s) à jour firmware disponible(s) !`
            : `✅ Tous vos appareils (${(res && res.checked) || 0}) sont à jour.`
        );
      } catch (err) {
        this._showToast(`Erreur vérif MAJ : ${(err && err.message) || err}`);
      }
    };
    const btnCheckOta = root.querySelector("#btn-check-ota");
    if (btnCheckOta) btnCheckOta.onclick = runCheckOta;
    const btnCheckOtaTop = root.querySelector("#btn-check-ota-top");
    if (btnCheckOtaTop) btnCheckOtaTop.onclick = runCheckOta;

    // Account sync and remove buttons
    root.querySelectorAll(".btn-sync-account").forEach((btn) => {
      btn.onclick = () => this._fetchDashboard(true);
    });
    root.querySelectorAll(".btn-remove-account").forEach((btn) => {
      btn.onclick = () => this._removeAccount(btn.dataset.entryId);
    });

    // Save device metadata rows
    root.querySelectorAll(".btn-save-device-meta").forEach((btn) => {
      btn.onclick = () => {
        const devId = btn.dataset.devId;
        const row = root.querySelector(`tr[data-manage-id="${devId}"]`);
        if (row) {
          const customName = row.querySelector(".input-custom-name").value;
          const forcedType = row.querySelector(".select-forced-type").value;
          const ip = row.querySelector(".input-ip").value;
          const rtsp = row.querySelector(".input-rtsp") ? row.querySelector(".input-rtsp").value : "";
          this._updateDeviceMeta(devId, customName, forcedType, ip, rtsp);
        }
      };
    });
  }

  _bindDynamicControls() {
    const root = this.shadowRoot;

    // OTA Firmware Update Fire Badge -> Open Glassmorphism Confirmation Modal
    root.querySelectorAll(".btn-trigger-ota").forEach((btn) => {
      btn.onclick = (ev) => {
        ev.stopPropagation();
        const devId = btn.dataset.devId;
        const devices = (this._dashboardData && this._dashboardData.devices) || [];
        const dev = devices.find((d) => d.id === devId);
        if (!dev) return;
        this._otaModalDev = dev;
        this.render();
      };
    });

    // OTA Confirmation Modal bindings
    const otaOverlay = root.querySelector("#ota-modal-overlay");
    if (otaOverlay && this._otaModalDev) {
      const closeModal = () => {
        this._otaModalDev = null;
        this.render();
      };
      otaOverlay.onclick = (ev) => {
        if (ev.target === otaOverlay) closeModal();
      };
      const btnClose = root.querySelector("#ota-modal-close");
      const btnCancel = root.querySelector("#ota-modal-cancel");
      const btnConfirm = root.querySelector("#ota-modal-confirm");
      if (btnClose) btnClose.onclick = closeModal;
      if (btnCancel) btnCancel.onclick = closeModal;
      if (btnConfirm) {
        btnConfirm.onclick = async () => {
          const targetDev = this._otaModalDev;
          if (!targetDev) return;
          btnConfirm.disabled = true;
          btnConfirm.textContent = "⏳ Lancement…";
          try {
            await this._hass.callWS({
              type: "domolink_tuya_oem/trigger_ota",
              device_id: targetDev.id,
              module_type: Number(targetDev.ota_module_type || 0),
            });
            this._otaModalDev = null;
            this._otaInProgressIds.add(targetDev.id);
            this._showToast(`🔥 Mise à jour firmware lancée sur ${targetDev.name || targetDev.id} !`);
            this._startPeriodicRefresh(4000);
            await this._fetchDashboard(true);
          } catch (err) {
            btnConfirm.disabled = false;
            btnConfirm.textContent = "🔥 Lancer la mise à jour";
            this._showToast(`❌ Échec lancement MAJ : ${(err && err.message) || err}`);
          }
        };
      }
    }

    // Live Camera Stream Buttons
    root.querySelectorAll("[data-live-cam]").forEach((btn) => {
      btn.onclick = () => {
        const devId = btn.dataset.liveCam;
        const devices = (this._dashboardData && this._dashboardData.devices) || [];
        const dev = devices.find((d) => d.id === devId);
        if (!dev) return;
        const targetEntity = dev.linked_camera_entity_id || dev.camera_entity_id;
        if (targetEntity) {
          this.dispatchEvent(new CustomEvent("hass-more-info", {
            detail: { entityId: targetEntity },
            bubbles: true,
            composed: true,
          }));
        } else if (dev.rtsp_url) {
          window.open(dev.rtsp_url, "_blank");
        } else {
          this._showToast("⚠️ Aucun flux caméra associé trouvé");
        }
      };
    });

    // DP Inspector toggles
    root.querySelectorAll("[data-toggle-dps]").forEach((btn) => {
      btn.onclick = () => {
        const devId = btn.dataset.toggleDps;
        if (this._expandedDps.has(devId)) {
          this._expandedDps.delete(devId);
        } else {
          this._expandedDps.add(devId);
        }
        this.render();
      };
    });

    // Light Power Toggles
    root.querySelectorAll(".ctrl-light-power").forEach((chk) => {
      chk.onchange = () => {
        this._sendDpAction(chk.dataset.devId, chk.checked ? "turn_on" : "turn_off");
      };
    });

    // Light Brightness Sliders
    root.querySelectorAll(".ctrl-light-bright").forEach((rng) => {
      rng.onchange = () => {
        this._sendDpAction(rng.dataset.devId, "set_brightness", { brightness: Number(rng.value) });
      };
    });

    // Light Color Temp Sliders
    root.querySelectorAll(".ctrl-light-temp").forEach((rng) => {
      rng.onchange = () => {
        this._sendDpAction(rng.dataset.devId, "set_color_temp", { kelvin: Number(rng.value) });
      };
    });

    // Light RGB Pickers
    root.querySelectorAll(".ctrl-light-color").forEach((picker) => {
      picker.onchange = () => {
        this._sendDpAction(picker.dataset.devId, "set_color", { hex: picker.value });
      };
    });

    // Switch Power Toggles
    root.querySelectorAll(".ctrl-switch-power").forEach((chk) => {
      chk.onchange = () => {
        this._sendDpAction(chk.dataset.devId, chk.checked ? "turn_on" : "turn_off");
      };
    });

    // Camera Private Toggles
    root.querySelectorAll(".ctrl-cam-private").forEach((chk) => {
      chk.onchange = () => {
        this._sendRawDp(chk.dataset.devId, "105", chk.checked);
      };
    });

    // Camera Motion Toggles
    root.querySelectorAll(".ctrl-cam-motion").forEach((chk) => {
      chk.onchange = () => {
        this._sendRawDp(chk.dataset.devId, "134", chk.checked);
      };
    });

    // Pet / Litter Box & Universal Actions & Toggles
    root.querySelectorAll(".btn-pet-action").forEach((btn) => {
      btn.onclick = () => {
        const val = btn.dataset.enumVal !== undefined
          ? btn.dataset.enumVal
          : (btn.dataset.next !== undefined ? btn.dataset.next === "true" : true);
        this._sendRawDp(btn.dataset.devId, btn.dataset.dp, val);
      };
    });

    root.querySelectorAll(".ctrl-pet-toggle").forEach((chk) => {
      chk.onchange = () => {
        this._sendRawDp(chk.dataset.devId, chk.dataset.dp, chk.checked);
      };
    });

    // DP Inspector Dynamic Controls
    root.querySelectorAll(".ctrl-dp-bool").forEach((chk) => {
      chk.onchange = () => {
        this._sendRawDp(chk.dataset.devId, chk.dataset.dp, chk.checked);
      };
    });

    root.querySelectorAll(".ctrl-dp-enum").forEach((sel) => {
      sel.onchange = () => {
        this._sendRawDp(sel.dataset.devId, sel.dataset.dp, sel.value);
      };
    });

    root.querySelectorAll(".ctrl-dp-value").forEach((rng) => {
      rng.onchange = () => {
        this._sendRawDp(rng.dataset.devId, rng.dataset.dp, Number(rng.value));
      };
    });

    // Cover open/stop/close buttons
    root.querySelectorAll(".ctrl-cover-btn").forEach((btn) => {
      btn.onclick = () => {
        this._sendRawDp(btn.dataset.devId, btn.dataset.dp, btn.dataset.val);
      };
    });

    // Climate temperature stepper buttons
    root.querySelectorAll(".ctrl-climate-step").forEach((btn) => {
      btn.onclick = () => {
        this._sendRawDp(btn.dataset.devId, btn.dataset.dp, Number(btn.dataset.nextRaw));
      };
    });

    // Clickable mode / speed enum pills
    root.querySelectorAll(".ctrl-mode-pill").forEach((btn) => {
      btn.onclick = () => {
        this._sendRawDp(btn.dataset.devId, btn.dataset.dp, btn.dataset.val);
      };
    });

    // Safe Smart Lock remote unlock / lock with confirmation
    root.querySelectorAll(".ctrl-lock-unlock").forEach((btn) => {
      btn.onclick = () => {
        if (window.confirm("Confirmer le déverrouillage à distance de cette serrure ?")) {
          this._sendRawDp(btn.dataset.devId, btn.dataset.dp, true);
        }
      };
    });
    root.querySelectorAll(".ctrl-lock-action").forEach((btn) => {
      btn.onclick = () => {
        const actionLabel = btn.dataset.label || "actionner";
        const nextVal = btn.dataset.val === "true";
        if (window.confirm(`Confirmer : ${actionLabel} cette serrure à distance ?`)) {
          this._sendRawDp(btn.dataset.devId, btn.dataset.dp, nextVal);
          setTimeout(() => this._fetchDashboard(true), 3500);
        }
      };
    });

    // Device technical sheet export & 1-click anonymized diagnostic copy
    root.querySelectorAll(".btn-export-device").forEach((btn) => {
      btn.onclick = () => {
        this._exportDeviceCard(btn.dataset.devId);
      };
    });
    root.querySelectorAll(".btn-copy-diag").forEach((btn) => {
      btn.onclick = (e) => {
        e.stopPropagation();
        this._copyDeviceDiagnostic(btn.dataset.devId, btn);
      };
    });
  }

  async _copyDeviceDiagnostic(devId, btn) {
    const devices = (this._dashboardData && this._dashboardData.devices) || [];
    const dev = devices.find((d) => d.id === devId);
    if (!dev) return;

    const maskId = (val) => {
      const s = String(val || "");
      return s.length > 4 ? `${s.slice(0, 4)}***` : "***";
    };
    const maskIp = (ip) => {
      if (!ip) return "";
      const parts = String(ip).split(".");
      return parts.length === 4 ? `${parts[0]}.${parts[1]}.***.***` : "***";
    };

    const diagData = {
      id: maskId(dev.id),
      name: dev.name,
      product_name: dev.product_name,
      brand_name: dev.brand_name,
      category: dev.category,
      device_type: dev.device_type,
      online: dev.online,
      lan_active: dev.lan_active,
      lan_method: dev.lan_method,
      ip: maskIp(dev.ip),
      local_key: "***REDACTED***",
      ota: {
        available: Boolean(dev.ota_available),
        in_progress: Boolean(dev.ota_in_progress),
        current_version: dev.ota_current_version || null,
        target_version: dev.ota_target_version || null,
        module_type: dev.ota_module_type ?? 0,
        progress: dev.ota_progress ?? null,
        status: dev.ota_status || "",
        desc: dev.ota_desc || "",
      },
      caps: {
        pet_caps: dev.pet_caps || {},
        lock_caps: dev.lock_caps || {},
        light_caps: dev.light_caps || {},
        climate_caps: dev.climate_caps || {},
        cover_caps: dev.cover_caps || {},
        camera_caps: dev.camera_caps || {},
      },
      parsed_dps: dev.parsed_dps,
      raw_dps: dev.raw_dps,
      export_date: new Date().toISOString(),
    };

    const text = JSON.stringify(diagData, null, 2);
    let copied = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch (_err) {
      copied = false;
    }
    if (!copied) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        copied = document.execCommand("copy");
      } catch (_err) {
        copied = false;
      }
      document.body.removeChild(ta);
    }

    if (btn) {
      const orig = btn.textContent;
      btn.textContent = copied ? "✓ Copié !" : "⚠️ Échec copie";
      setTimeout(() => { btn.textContent = orig; }, 2200);
    }
  }

  _exportDeviceCard(devId) {
    const devices = (this._dashboardData && this._dashboardData.devices) || [];
    const dev = devices.find((d) => d.id === devId);
    if (!dev) return;

    const exportData = {
      id: dev.id,
      name: dev.name,
      product_name: dev.product_name,
      brand_name: dev.brand_name,
      category: dev.category,
      device_type: dev.device_type,
      online: dev.online,
      lan_active: dev.lan_active,
      lan_method: dev.lan_method,
      ip: dev.ip,
      masked_local_key: dev.masked_local_key || "",
      parsed_dps: dev.parsed_dps,
      raw_dps: dev.raw_dps,
      export_date: new Date().toISOString(),
    };

    const blob = new Blob([JSON.stringify(exportData, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${dev.name.replace(/[^a-zA-Z0-9_-]/g, "_")}_fiche_technique.json`;
    a.click();
    URL.revokeObjectURL(url);
    this._showToast(`📄 Fiche technique exportée pour ${dev.name}`);
  }
}

function is_bool(val) {
  return typeof val === "boolean";
}

customElements.define("domolink-tuya-panel", DomolinkTuyaPanel);
