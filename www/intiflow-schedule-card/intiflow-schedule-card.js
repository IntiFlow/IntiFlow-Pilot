class IntiFlowScheduleCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._selectedDays = new Set([0, 1, 2, 3, 4]); // Mon-Fri default
    this._brushAction = "force_on";
    this._isPainting = false;
    this._pendingSlots = new Map(); // key: `${day}:${slot}` -> action
    this._resolution = "60"; // "60" (1h), "30" (30m), "15" (15m)
    this._statusMessage = "";
  }

  static getConfigElement() {
    return document.createElement("intiflow-schedule-card-editor");
  }

  static getStubConfig() {
    return {
      title: "Planification IntiFlow",
      entity: "",
      load_id: "",
      default_resolution: "60"
    };
  }

  setConfig(config) {
    if (!config || (!config.entity && !config.load_id)) {
      throw new Error("Veuillez sélectionner une entité Décision ou renseigner un load_id.");
    }
    this._config = {
      title: config.title || "Planification hebdomadaire",
      entity: config.entity || "",
      load_id: config.load_id || "",
      default_resolution: ["60", "30", "15"].includes(String(config.default_resolution))
        ? String(config.default_resolution)
        : "60",
    };
    this._resolution = this._config.default_resolution;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._config.entity && hass.states[this._config.entity]) {
      const attrLoadId = hass.states[this._config.entity].attributes.load_id;
      if (attrLoadId) {
        this._config.load_id = attrLoadId;
      }
    }
    this._updateGridVisuals();
    this._updateHeaderMeta();
  }

  _getLoadId() {
    if (this._config.load_id) return this._config.load_id;
    if (this._config.entity && this._hass && this._hass.states[this._config.entity]) {
      return this._hass.states[this._config.entity].attributes.load_id || "";
    }
    return "";
  }

  _getServerSchedule() {
    if (!this._hass || !this._config.entity) return null;
    const st = this._hass.states[this._config.entity];
    if (!st || !st.attributes || !st.attributes.weekly_schedule) return null;
    return st.attributes.weekly_schedule;
  }

  _getSlotAction(day, slot) {
    const key = `${day}:${slot}`;
    if (this._pendingSlots.has(key)) {
      return this._pendingSlots.get(key);
    }
    const sched = this._getServerSchedule();
    if (sched && Array.isArray(sched[String(day)]) && sched[String(day)][slot]) {
      return sched[String(day)][slot];
    }
    return "auto_surplus";
  }

  _paintSlot(day, slot) {
    const key = `${day}:${slot}`;
    this._pendingSlots.set(key, this._brushAction);
    this._updateCellElement(day, slot);
    this._updatePendingBar();
  }

  _selectDayPreset(mode) {
    this._selectedDays.clear();
    if (mode === "weekday") {
      [0, 1, 2, 3, 4].forEach((d) => this._selectedDays.add(d));
    } else if (mode === "weekend") {
      [5, 6].forEach((d) => this._selectedDays.add(d));
    } else if (mode === "all") {
      [0, 1, 2, 3, 4, 5, 6].forEach((d) => this._selectedDays.add(d));
    } else if (mode === "today") {
      const jsDay = new Date().getDay();
      const monIndex = jsDay === 0 ? 6 : jsDay - 1;
      this._selectedDays.add(monIndex);
    }
    this._render();
  }

  _applyRangeToSelectedDays(startSlot, endSlot, action) {
    const days = this._selectedDays.size > 0 ? Array.from(this._selectedDays) : [0, 1, 2, 3, 4, 5, 6];
    for (const d of days) {
      for (let s = startSlot; s <= endSlot; s++) {
        this._pendingSlots.set(`${d}:${s}`, action);
      }
    }
    this._updateGridVisuals();
    this._updatePendingBar();
  }

  async _callPreset(presetName) {
    const loadId = this._getLoadId();
    if (!this._hass || !loadId) {
      this._statusMessage = "load_id introuvable.";
      this._updatePendingBar();
      return;
    }
    this._statusMessage = "Application du préréglage...";
    this._updatePendingBar();
    try {
      await this._hass.callService("intiflow_pilot", "apply_schedule_preset", {
        load_id: loadId,
        preset: presetName,
      });
      this._pendingSlots.clear();
      this._statusMessage = "Préréglage appliqué.";
    } catch (err) {
      this._statusMessage = `Erreur : ${err.message || err}`;
    }
    this._updateGridVisuals();
    this._updatePendingBar();
  }

  async _savePendingSlots() {
    const loadId = this._getLoadId();
    if (!this._hass || !loadId) {
      this._statusMessage = "load_id introuvable.";
      this._updatePendingBar();
      return;
    }
    if (this._pendingSlots.size === 0) return;

    const byDay = new Map();
    for (const [key, action] of this._pendingSlots.entries()) {
      const [dStr, sStr] = key.split(":");
      const day = Number(dStr);
      const slot = Number(sStr);
      if (!byDay.has(day)) byDay.set(day, new Map());
      byDay.get(day).set(slot, action);
    }

    this._statusMessage = "Enregistrement...";
    this._updatePendingBar();

    try {
      for (const [day, slotMap] of byDay.entries()) {
        const sortedSlots = Array.from(slotMap.keys()).sort((a, b) => a - b);
        let runStart = null;
        let runEnd = null;
        let runAction = null;

        const flushRun = async () => {
          if (runStart !== null && runEnd !== null && runAction !== null) {
            await this._hass.callService("intiflow_pilot", "set_schedule_slots", {
              load_id: loadId,
              day: day,
              start_slot: runStart,
              end_slot: runEnd,
              action: runAction,
            });
          }
          runStart = null;
          runEnd = null;
          runAction = null;
        };

        for (const slot of sortedSlots) {
          const act = slotMap.get(slot);
          if (runStart === null) {
            runStart = slot;
            runEnd = slot;
            runAction = act;
          } else if (act === runAction && slot === runEnd + 1) {
            runEnd = slot;
          } else {
            await flushRun();
            runStart = slot;
            runEnd = slot;
            runAction = act;
          }
        }
        await flushRun();
      }

      this._pendingSlots.clear();
      this._statusMessage = "Planification enregistrée.";
    } catch (err) {
      this._statusMessage = `Erreur : ${err.message || err}`;
    }

    this._updateGridVisuals();
    this._updatePendingBar();
  }

  _discardPendingSlots() {
    this._pendingSlots.clear();
    this._statusMessage = "Modifications annulées.";
    this._updateGridVisuals();
    this._updatePendingBar();
  }

  _getStepSlots() {
    if (this._resolution === "15") return 1;
    if (this._resolution === "30") return 2;
    return 4;
  }

  _resolveBlockAction(day, baseSlot, stepSlots) {
    const first = this._getSlotAction(day, baseSlot);
    for (let offset = 1; offset < stepSlots; offset++) {
      if (this._getSlotAction(day, baseSlot + offset) !== first) {
        return first;
      }
    }
    return first;
  }

  _isBlockPending(day, baseSlot, stepSlots) {
    for (let offset = 0; offset < stepSlots; offset++) {
      if (this._pendingSlots.has(`${day}:${baseSlot + offset}`)) return true;
    }
    return false;
  }

  _updateCellElement(day, slot) {
    const stepSlots = this._getStepSlots();
    const blockSlot = Math.floor(slot / stepSlots) * stepSlots;
    const el = this.shadowRoot?.querySelector(`.slot-cell[data-day="${day}"][data-slot="${blockSlot}"]`);
    if (!el) return;
    const action = this._resolveBlockAction(day, blockSlot, stepSlots);
    el.dataset.action = action;
    el.classList.remove("act-force_on", "act-auto_surplus", "act-blocked", "is-pending");
    el.classList.add(`act-${action}`);
    if (this._isBlockPending(day, blockSlot, stepSlots)) {
      el.classList.add("is-pending");
    }
  }

  _updateGridVisuals() {
    if (!this.shadowRoot) return;
    const stepSlots = this._getStepSlots();
    const cells = this.shadowRoot.querySelectorAll(".slot-cell");
    cells.forEach((el) => {
      const day = Number(el.dataset.day);
      const slot = Number(el.dataset.slot);
      const action = this._resolveBlockAction(day, slot, stepSlots);
      el.dataset.action = action;
      el.classList.remove("act-force_on", "act-auto_surplus", "act-blocked", "is-pending");
      el.classList.add(`act-${action}`);
      if (this._isBlockPending(day, slot, stepSlots)) {
        el.classList.add("is-pending");
      }
    });
  }

  _updateHeaderMeta() {
    if (!this.shadowRoot || !this._hass || !this._config.entity) return;
    const st = this._hass.states[this._config.entity];
    const badge = this.shadowRoot.querySelector(".live-meta");
    if (!badge) return;
    if (!st) {
      badge.textContent = "Capteur non trouvé";
      return;
    }
    const reason = st.attributes?.reason_code || st.state || "";
    const displayReason = st.state || reason;
    const slotAction = st.attributes?.current_slot_action || "";
    badge.textContent = `Créneau actuel : ${slotAction} · ${displayReason}`;
  }

  _updatePendingBar() {
    if (!this.shadowRoot) return;
    const countEl = this.shadowRoot.querySelector(".pending-count");
    const msgEl = this.shadowRoot.querySelector(".status-msg");
    const saveBtn = this.shadowRoot.querySelector(".btn-save");
    const discardBtn = this.shadowRoot.querySelector(".btn-discard");
    const n = this._pendingSlots.size;
    if (countEl) {
      countEl.textContent = n > 0 ? `${n} créneau(x) modifié(s)` : "Synchronisé";
    }
    if (msgEl) {
      msgEl.textContent = this._statusMessage;
    }
    if (saveBtn) saveBtn.disabled = n === 0;
    if (discardBtn) discardBtn.disabled = n === 0;
  }

  _renderBrandLogo() {
    return `
      <svg class="brand-logo" width="32" height="32" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
        <defs>
          <linearGradient id="intiFlowWave" x1="10" y1="40" x2="54" y2="24" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stop-color="#0A84FF"/>
            <stop offset="55%" stop-color="#00A8E8"/>
            <stop offset="100%" stop-color="#19E6C1"/>
          </linearGradient>
        </defs>
        <g fill="#F5A623">
          <polygon points="32,3 29.5,14 34.5,14"/>
          <polygon points="32,61 29.5,50 34.5,50"/>
          <polygon points="3,32 14,29.5 14,34.5"/>
          <polygon points="61,32 50,29.5 50,34.5"/>
          <polygon points="11.5,11.5 18,20.5 21.5,17"/>
          <polygon points="52.5,52.5 46,43.5 42.5,47"/>
          <polygon points="52.5,11.5 42.5,17 46,20.5"/>
          <polygon points="11.5,52.5 21.5,47 18,43.5"/>
        </g>
        <circle cx="32" cy="32" r="13" stroke="#F5A623" stroke-width="3.2"/>
        <path d="M13 33C13 26.5 19.5 24 25.5 29.5L38.5 34.5C44.5 40 51 37.5 51 31C51 24.5 44.5 22 38.5 27.5L25.5 36.5C19.5 42 13 39.5 13 33Z"
              stroke="url(#intiFlowWave)" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
    `;
  }

  _render() {
    if (!this.shadowRoot) return;

    const days = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"];
    const now = new Date();
    const currentJsDay = now.getDay();
    const currentDayIdx = currentJsDay === 0 ? 6 : currentJsDay - 1;
    const currentSlot15 = now.getHours() * 4 + Math.floor(now.getMinutes() / 15);

    const stepSlots = this._getStepSlots();
    const totalRows = Math.floor(96 / stepSlots);

    let rowsHtml = "";
    for (let r = 0; r < totalRows; r++) {
      const slot = r * stepSlots;
      const totalMins = slot * 15;
      const hh = String(Math.floor(totalMins / 60)).padStart(2, "0");
      const mm = String(totalMins % 60).padStart(2, "0");
      const label = `${hh}:${mm}`;
      const isHourMark = slot % 4 === 0;

      let cellsHtml = "";
      for (let d = 0; d < 7; d++) {
        const isNow = d === currentDayIdx && slot <= currentSlot15 && currentSlot15 < slot + stepSlots;
        const action = this._resolveBlockAction(d, slot, stepSlots);
        const pendingCls = this._isBlockPending(d, slot, stepSlots) ? " is-pending" : "";
        const nowCls = isNow ? " is-now" : "";
        cellsHtml += `
          <div
            class="slot-cell act-${action}${pendingCls}${nowCls}"
            data-day="${d}"
            data-slot="${slot}"
            title="${days[d]} ${label} — ${action}"
          ></div>
        `;
      }

      rowsHtml += `
        <div class="grid-row ${isHourMark ? "hour-border" : ""}">
          <div class="time-label ${isHourMark ? "is-hour" : ""}">${isHourMark || this._resolution !== "60" ? label : ""}</div>
          ${cellsHtml}
        </div>
      `;
    }

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          --bg-card: #0B1324;
          --bg-surface: #121E36;
          --bg-grid: #080E1B;
          --border-ui: rgba(245, 166, 35, 0.22);
          /* Palette tirée du logo IntiFlow */
          --logo-gold: #F5A623;
          --logo-blue: #00A8E8;
          --logo-red: #C93B3B;
          --text-main: #F3EFE6;
          --text-muted: #9AA7BE;
          display: block;
          font-family: var(--primary-font-family, system-ui, -apple-system, sans-serif);
        }
        ha-card {
          background: var(--bg-card);
          color: var(--text-main);
          border: 1px solid var(--border-ui);
          border-radius: 16px;
          padding: 16px;
        }
        .header {
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          align-items: center;
          gap: 8px;
          margin-bottom: 12px;
        }
        .title-wrap {
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .brand-logo {
          flex-shrink: 0;
          filter: drop-shadow(0 2px 6px rgba(0, 168, 232, 0.25));
        }
        .title-stack {
          display: flex;
          flex-direction: column;
          line-height: 1.15;
        }
        .title {
          font-size: 1.08rem;
          font-weight: 600;
          color: var(--text-main);
        }
        .brand-sub {
          font-size: 0.64rem;
          letter-spacing: 0.12em;
          text-transform: uppercase;
          color: var(--logo-blue);
          font-weight: 600;
          margin-top: 2px;
        }
        .live-meta {
          font-size: 0.78rem;
          color: var(--logo-gold);
          background: rgba(245, 166, 35, 0.14);
          padding: 4px 10px;
          border-radius: 999px;
        }
        .toolbar {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          align-items: center;
          justify-content: space-between;
          background: var(--bg-surface);
          border-radius: 12px;
          padding: 10px;
          margin-bottom: 10px;
        }
        .group {
          display: flex;
          flex-wrap: wrap;
          gap: 6px;
          align-items: center;
        }
        .group-label {
          font-size: 0.75rem;
          color: var(--text-muted);
          margin-right: 2px;
        }
        button {
          appearance: none;
          border: none;
          background: rgba(255, 255, 255, 0.06);
          color: var(--text-main);
          border-radius: 8px;
          padding: 6px 10px;
          font-size: 0.78rem;
          cursor: pointer;
        }
        button:hover:not(:disabled) {
          background: rgba(255, 255, 255, 0.14);
        }
        button.active {
          background: var(--logo-gold);
          color: #0B1324;
          font-weight: 600;
        }
        button.brush-force_on.active {
          background: var(--logo-blue);
          color: #080E1B;
          font-weight: 700;
        }
        button.brush-auto_surplus.active {
          background: var(--logo-gold);
          color: #080E1B;
          font-weight: 700;
        }
        button.brush-blocked.active {
          background: var(--logo-red);
          color: #FFFFFF;
          font-weight: 700;
        }
        button:disabled {
          opacity: 0.35;
          cursor: not-allowed;
        }
        .days-bar {
          display: grid;
          grid-template-columns: 52px repeat(7, 1fr);
          gap: 3px;
          margin-bottom: 6px;
          align-items: center;
        }
        .day-btn {
          text-align: center;
          padding: 6px 4px;
          font-weight: 600;
        }
        .day-btn.selected {
          background: rgba(0, 168, 232, 0.25);
          color: var(--logo-blue);
        }
        .day-btn.is-today {
          box-shadow: inset 0 -2px 0 var(--logo-gold);
        }
        .grid-scroll {
          max-height: 360px;
          overflow-y: auto;
          border-radius: 10px;
          padding: 6px;
          background: var(--bg-grid);
          user-select: none;
        }
        .grid-row {
          display: grid;
          grid-template-columns: 52px repeat(7, 1fr);
          gap: 3px;
          margin-bottom: 2px;
        }
        .grid-row.hour-border {
          margin-top: 4px;
        }
        .time-label {
          font-size: 0.7rem;
          color: var(--text-muted);
          display: flex;
          align-items: center;
          justify-content: flex-end;
          padding-right: 6px;
        }
        .time-label.is-hour {
          color: var(--text-main);
          font-weight: 500;
        }
        .slot-cell {
          position: relative;
          height: 18px;
          border: none;
          outline: none;
          border-radius: 3px;
          background: rgba(245, 166, 35, 0.72);
          cursor: crosshair;
          overflow: hidden;
        }
        .slot-cell.act-force_on {
          background: var(--logo-blue);
        }
        .slot-cell.act-auto_surplus {
          background: var(--logo-gold);
        }
        .slot-cell.act-blocked {
          background: var(--logo-red);
        }
        .slot-cell.act-blocked::after {
          content: "";
          position: absolute;
          left: -15%;
          top: 50%;
          width: 130%;
          height: 2px;
          background: rgba(255, 255, 255, 0.85);
          transform: rotate(-32deg);
          pointer-events: none;
        }
        .slot-cell.is-pending {
          filter: brightness(1.22);
        }
        .slot-cell.is-now {
          box-shadow: inset 0 0 0 2px #FFFFFF;
        }
        .footer {
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          align-items: center;
          gap: 8px;
          margin-top: 10px;
          padding-top: 10px;
        }
        .pending-info {
          display: flex;
          flex-direction: column;
          gap: 2px;
        }
        .pending-count {
          font-size: 0.8rem;
          font-weight: 600;
          color: var(--text-main);
        }
        .status-msg {
          font-size: 0.75rem;
          color: var(--logo-gold);
        }
        .btn-save {
          background: var(--logo-gold);
          color: #080E1B;
          font-weight: 700;
        }
      </style>
      <ha-card>
        <div class="header">
          <div class="title-wrap">
            ${this._renderBrandLogo()}
            <div class="title-stack">
              <div class="title">${this._config.title}</div>
              <span class="brand-sub">IntiFlow • Solar Orchestration</span>
            </div>
          </div>
          <div class="live-meta">ID : ${this._getLoadId() || "—"}</div>
        </div>

        <div class="toolbar">
          <div class="group">
            <span class="group-label">Pinceau :</span>
            <button type="button" class="brush-btn brush-force_on ${this._brushAction === "force_on" ? "active" : ""}" data-brush="force_on">HC / Forcé</button>
            <button type="button" class="brush-btn brush-auto_surplus ${this._brushAction === "auto_surplus" ? "active" : ""}" data-brush="auto_surplus">Surplus Auto</button>
            <button type="button" class="brush-btn brush-blocked ${this._brushAction === "blocked" ? "active" : ""}" data-brush="blocked">Bloqué</button>
          </div>
          <div class="group">
            <span class="group-label">Pas :</span>
            <button type="button" class="res-btn ${this._resolution === "60" ? "active" : ""}" data-res="60">1h</button>
            <button type="button" class="res-btn ${this._resolution === "30" ? "active" : ""}" data-res="30">30m</button>
            <button type="button" class="res-btn ${this._resolution === "15" ? "active" : ""}" data-res="15">15m</button>
          </div>
        </div>

        <div class="toolbar">
          <div class="group">
            <span class="group-label">Jours :</span>
            <button type="button" class="sel-preset" data-sel="weekday">Lun–Ven</button>
            <button type="button" class="sel-preset" data-sel="weekend">Week-end</button>
            <button type="button" class="sel-preset" data-sel="all">7 jours</button>
            <button type="button" class="sel-preset" data-sel="today">Aujourd'hui</button>
          </div>
          <div class="group">
            <span class="group-label">Appliquer sélection :</span>
            <button type="button" class="bulk-act" data-action="force_on">Forcer</button>
            <button type="button" class="bulk-act" data-action="auto_surplus">Surplus</button>
            <button type="button" class="bulk-act" data-action="blocked">Bloqué</button>
          </div>
        </div>

        <div class="toolbar">
          <div class="group">
            <span class="group-label">Préréglages (7j) :</span>
            <button type="button" class="preset-btn" data-preset="all_surplus">100% Surplus</button>
            <button type="button" class="preset-btn" data-preset="offpeak_night_surplus_day">HC Nuit + Surplus Jour</button>
            <button type="button" class="preset-btn" data-preset="all_blocked">Tout Bloqué</button>
          </div>
        </div>

        <div class="days-bar">
          <div></div>
          ${days
            .map((dLabel, idx) => {
              const selCls = this._selectedDays.has(idx) ? "selected" : "";
              const todCls = idx === currentDayIdx ? "is-today" : "";
              return `<button type="button" class="day-btn ${selCls} ${todCls}" data-day-toggle="${idx}">${dLabel}</button>`;
            })
            .join("")}
        </div>

        <div class="grid-scroll">
          ${rowsHtml}
        </div>

        <div class="footer">
          <div class="pending-info">
            <div class="pending-count">Synchronisé</div>
            <div class="status-msg">${this._statusMessage}</div>
          </div>
          <div class="group">
            <button type="button" class="btn-discard" disabled>Annuler</button>
            <button type="button" class="btn-save" disabled>Enregistrer</button>
          </div>
        </div>
      </ha-card>
    `;

    this._bindEvents();
    this._updatePendingBar();
    this._updateHeaderMeta();
  }

  _bindEvents() {
    const root = this.shadowRoot;
    if (!root) return;

    root.querySelectorAll(".brush-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._brushAction = btn.dataset.brush;
        root.querySelectorAll(".brush-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
      });
    });

    root.querySelectorAll(".res-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._resolution = btn.dataset.res;
        this._render();
      });
    });

    root.querySelectorAll(".sel-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._selectDayPreset(btn.dataset.sel);
      });
    });

    root.querySelectorAll(".bulk-act").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._applyRangeToSelectedDays(0, 95, btn.dataset.action);
      });
    });

    root.querySelectorAll(".preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._callPreset(btn.dataset.preset);
      });
    });

    root.querySelectorAll(".day-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const d = Number(btn.dataset.dayToggle);
        if (this._selectedDays.has(d)) {
          this._selectedDays.delete(d);
          btn.classList.remove("selected");
        } else {
          this._selectedDays.add(d);
          btn.classList.add("selected");
        }
      });
    });

    const stepSlots = this._getStepSlots();
    const paintTarget = (cell) => {
      const d = Number(cell.dataset.day);
      const baseSlot = Number(cell.dataset.slot);
      for (let offset = 0; offset < stepSlots; offset++) {
        this._paintSlot(d, baseSlot + offset);
      }
    };

    root.querySelectorAll(".slot-cell").forEach((cell) => {
      cell.style.touchAction = "none";
      cell.addEventListener("pointerdown", (e) => {
        e.preventDefault();
        this._isPainting = true;
        try {
          if (cell.setPointerCapture) cell.setPointerCapture(e.pointerId);
        } catch (_) {}
        paintTarget(cell);
      });
      cell.addEventListener("pointerenter", () => {
        if (this._isPainting) {
          paintTarget(cell);
        }
      });
      cell.addEventListener("pointermove", (e) => {
        if (!this._isPainting) return;
        const el = root.elementFromPoint
          ? root.elementFromPoint(e.clientX, e.clientY)
          : null;
        if (el && el.classList && el.classList.contains("slot-cell")) {
          paintTarget(el);
        }
      });
    });

    const stopPainting = () => {
      this._isPainting = false;
    };
    root.addEventListener("pointerup", stopPainting);
    root.addEventListener("pointercancel", stopPainting);
    root.addEventListener("pointerleave", stopPainting);

    const saveBtn = root.querySelector(".btn-save");
    const discardBtn = root.querySelector(".btn-discard");
    if (saveBtn) saveBtn.addEventListener("click", () => this._savePendingSlots());
    if (discardBtn) discardBtn.addEventListener("click", () => this._discardPendingSlots());
  }
}

class IntiFlowScheduleCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
  }

  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._populateEntityDropdown();
  }

  _emitChange() {
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: this._config },
        bubbles: true,
        composed: true,
      })
    );
  }

  _populateEntityDropdown() {
    const selectEl = this.shadowRoot?.querySelector(".cfg-entity");
    if (!selectEl || !this._hass) return;

    const currentVal = this._config.entity || "";
    const allIds = Object.keys(this._hass.states || {}).sort();

    // Only keep IntiFlow Pilot load decision sensors (which carry both weekly_schedule and load_id)
    const loadDecisionIds = allIds.filter((eid) => {
      if (!eid.startsWith("sensor.")) return false;
      const attrs = this._hass.states[eid]?.attributes || {};
      return Boolean(attrs.load_id && attrs.weekly_schedule);
    });

    let opts = `<option value="">-- Choisir un appareil piloté --</option>`;
    for (const eid of loadDecisionIds) {
      const attrs = this._hass.states[eid]?.attributes || {};
      const fname = attrs.friendly_name || eid;
      const sel = eid === currentVal ? "selected" : "";
      opts += `<option value="${eid}" ${sel}>${fname}</option>`;
    }
    selectEl.innerHTML = opts;
  }

  _render() {
    if (!this.shadowRoot) return;
    this.shadowRoot.innerHTML = `
      <style>
        .row { display: flex; flex-direction: column; gap: 4px; margin-bottom: 14px; }
        label { font-size: 0.85rem; font-weight: 600; }
        .help { font-size: 0.76rem; color: var(--secondary-text-color, #9aa7be); line-height: 1.35; }
        input, select {
          padding: 8px;
          border-radius: 6px;
          border: 1px solid var(--divider-color, #555);
          background: var(--card-background-color, #162033);
          color: var(--primary-text-color, #f3efe6);
        }
      </style>
      <div class="row">
        <label>Titre de la carte</label>
        <input type="text" class="cfg-title" value="${this._config.title || ""}" />
        <div class="help">Texte affiché en haut de la carte de planification.</div>
      </div>
      <div class="row">
        <label>Entité Décision</label>
        <select class="cfg-entity"></select>
        <div class="help">Sélectionne le capteur de décision correspondant à l'appareil à piloter configuré dans IntiFlow Pilot.</div>
      </div>
      <div class="row">
        <label>Résolution par défaut</label>
        <select class="cfg-res">
          <option value="60" ${this._config.default_resolution === "60" || !this._config.default_resolution ? "selected" : ""}>1 heure</option>
          <option value="30" ${this._config.default_resolution === "30" ? "selected" : ""}>30 minutes</option>
          <option value="15" ${this._config.default_resolution === "15" ? "selected" : ""}>15 minutes</option>
        </select>
        <div class="help">Pas d'affichage initial de la grille (1 heure, 30 minutes ou 15 minutes).</div>
      </div>
    `;

    this._populateEntityDropdown();

    this.shadowRoot.querySelector(".cfg-title")?.addEventListener("input", (e) => {
      this._config = { ...this._config, title: e.target.value };
      this._emitChange();
    });
    this.shadowRoot.querySelector(".cfg-entity")?.addEventListener("change", (e) => {
      const eid = e.target.value;
      const loadId = eid && this._hass?.states?.[eid]?.attributes?.load_id
        ? this._hass.states[eid].attributes.load_id
        : "";
      this._config = { ...this._config, entity: eid, load_id: loadId };
      this._emitChange();
    });
    this.shadowRoot.querySelector(".cfg-res")?.addEventListener("change", (e) => {
      this._config = { ...this._config, default_resolution: e.target.value };
      this._emitChange();
    });
  }
}

customElements.define("intiflow-schedule-card", IntiFlowScheduleCard);
customElements.define("intiflow-schedule-card-editor", IntiFlowScheduleCardEditor);

window.customCards = window.customCards || [];
window.customCards.push({
  type: "intiflow-schedule-card",
  name: "IntiFlow Schedule Grid",
  description: "Grille hebdomadaire visuelle de planification HC / Surplus / Bloqué pour IntiFlow Pilot.",
});
