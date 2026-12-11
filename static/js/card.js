/* 卡管理：列表、批量勾选、续费/延期、到期提醒、Excel 导入 */
(function () {
  "use strict";

  const DAYS = { week: 7, month: 30, quarter: 90, year: 365 };
  const state = { page: 1, query: "", stateFilter: "", typeFilter: "", rows: {}, vehicles: [], selected: new Set() };
  const body = document.getElementById("tableBody");
  const form = document.getElementById("cardForm");
  const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("cardModal"));
  const importModal = bootstrap.Modal.getOrCreateInstance(document.getElementById("importModal"));
  const renewModal = bootstrap.Modal.getOrCreateInstance(document.getElementById("renewModal"));
  const extendModal = bootstrap.Modal.getOrCreateInstance(document.getElementById("extendModal"));
  const vehicleSelect = document.getElementById("vehicleSelect");
  const checkAll = document.getElementById("checkAll");

  function rowHtml(item) {
    const badgeClass = item.status_display === "生效中" ? "badge-monthly"
      : item.status_display === "已过期" ? "badge-anomaly" : "badge-soft";
    const warn = item.expiring ? ' class="table-warning"' : "";
    return "<tr" + warn + ">" +
      '<td><input type="checkbox" class="form-check-input row-check" value="' + item.id + '"' +
      (state.selected.has(item.id) ? " checked" : "") + "></td>" +
      "<td>" + App.plate(item.plate_no) + "</td>" +
      "<td>" + App.escape(item.owner_name) + "</td>" +
      '<td><span class="badge badge-soft">' + App.escape(item.card_type_display) + "</span></td>" +
      "<td>" + item.start_date + "</td>" +
      "<td>" + item.end_date + (item.expiring ? ' <span class="badge bg-warning text-dark">临期</span>' : "") + "</td>" +
      "<td>" + item.amount + "</td>" +
      "<td>" + (item.days_left >= 0 ? item.days_left + " 天" : '<span class="text-danger">已到期</span>') + "</td>" +
      '<td><span class="badge ' + badgeClass + '">' + item.status_display + "</span></td>" +
      '<td class="text-end table-actions">' +
      '<button class="btn btn-outline-primary btn-sm" data-edit="' + item.id + '">编辑</button>' +
      (item.status === "active"
        ? '<button class="btn btn-outline-danger btn-sm" data-void="' + item.id + '">作废</button>' : "") +
      "</td></tr>";
  }

  function syncSelection() {
    document.getElementById("selectedCount").textContent = state.selected.size;
    document.getElementById("renewBtn").disabled = !state.selected.size;
    document.getElementById("extendBtn").disabled = !state.selected.size;
    const boxes = body.querySelectorAll(".row-check");
    checkAll.checked = boxes.length > 0 &&
      Array.prototype.every.call(boxes, function (box) { return box.checked; });
  }

  async function load(page) {
    state.page = page || 1;
    body.innerHTML = '<tr><td colspan="10" class="text-center text-muted py-4">加载中…</td></tr>';
    try {
      const res = await App.get("/api/cards/", {
        q: state.query, state: state.stateFilter, card_type: state.typeFilter, page: state.page
      });
      if (!res.status) { App.toast(res.error, "error"); return; }
      const data = res.data;
      state.rows = {};
      data.results.forEach(function (item) { state.rows[item.id] = item; });
      body.innerHTML = data.results.length
        ? data.results.map(rowHtml).join("")
        : '<tr><td colspan="10" class="empty-state">暂无卡记录</td></tr>';
      document.getElementById("totalText").textContent = "共 " + data.total + " 条";
      App.renderPagination(document.getElementById("pagination"), data, load);
      bindActions();
      syncSelection();
    } catch (err) {
      App.toast("加载失败：" + err.message, "error");
    }
  }

  function bindActions() {
    body.querySelectorAll("[data-edit]").forEach(function (btn) {
      btn.addEventListener("click", function () { openModal(state.rows[this.getAttribute("data-edit")]); });
    });
    body.querySelectorAll("[data-void]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const item = state.rows[this.getAttribute("data-void")];
        const sure = await App.confirm("确定作废「" + item.plate_no + "」的这张卡？", "作废确认");
        if (!sure) { return; }
        const res = await App.post("/api/cards/" + item.id + "/void/", {});
        if (res.status) { App.toast("已作废"); load(state.page); }
        else { App.toast(res.error, "error"); }
      });
    });
    body.querySelectorAll(".row-check").forEach(function (box) {
      box.addEventListener("change", function () {
        const id = parseInt(this.value, 10);
        if (this.checked) { state.selected.add(id); } else { state.selected.delete(id); }
        syncSelection();
      });
    });
  }

  checkAll.addEventListener("change", function () {
    body.querySelectorAll(".row-check").forEach(function (box) {
      box.checked = checkAll.checked;
      const id = parseInt(box.value, 10);
      if (checkAll.checked) { state.selected.add(id); } else { state.selected.delete(id); }
    });
    syncSelection();
  });

  async function loadVehicles() {
    const res = await App.get("/api/vehicles/", { all: 1 });
    if (!res.status) { return; }
    state.vehicles = res.data.results;
    vehicleSelect.innerHTML = state.vehicles.map(function (item) {
      return '<option value="' + item.id + '">' + item.plate_no + " · " + item.owner_name + "</option>";
    }).join("");
  }

  function endByType(startValue, type) {
    const days = DAYS[type];
    if (!startValue || !days) { return ""; }
    const date = new Date(startValue + "T00:00:00");
    date.setDate(date.getDate() + days);
    return date.toISOString().slice(0, 10);
  }

  function openModal(item) {
    form.reset();
    App.clearErrors(form);
    document.getElementById("cardId").value = item ? item.id : "";
    document.getElementById("modalTitle").textContent = item ? "编辑卡" : "新增卡";
    const today = new Date().toISOString().slice(0, 10);
    document.getElementById("startDate").value = item ? item.start_date : today;
    document.getElementById("endDate").value = item ? item.end_date : endByType(today, "month");
    if (item) {
      vehicleSelect.value = String(item.vehicle_id);
      document.getElementById("cardType").value = item.card_type;
      form.amount.value = item.amount;
      form.status.value = item.status;
      form.remark.value = item.remark || "";
    } else if (state.vehicles.length) {
      vehicleSelect.value = String(state.vehicles[0].id);
    }
    modal.show();
  }

  document.getElementById("cardType").addEventListener("change", function () {
    if (document.getElementById("cardId").value) { return; }
    const end = endByType(document.getElementById("startDate").value, this.value);
    if (end) { document.getElementById("endDate").value = end; }
  });

  document.getElementById("addBtn").addEventListener("click", async function () {
    await loadVehicles();
    openModal(null);
  });

  document.getElementById("searchBtn").addEventListener("click", function () {
    state.query = document.getElementById("searchInput").value.trim();
    state.stateFilter = document.getElementById("stateSelect").value;
    state.typeFilter = document.getElementById("typeSelect").value;
    load(1);
  });
  document.getElementById("searchInput").addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); document.getElementById("searchBtn").click(); }
  });
  document.getElementById("resetBtn").addEventListener("click", function () {
    document.getElementById("searchInput").value = "";
    document.getElementById("stateSelect").value = "";
    document.getElementById("typeSelect").value = "";
    state.query = ""; state.stateFilter = ""; state.typeFilter = "";
    load(1);
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    App.clearErrors(form);
    const start = document.getElementById("startDate").value;
    const end = document.getElementById("endDate").value;
    if (start && end && end < start) {
      App.showErrors(form, { end_date: ["到期日期不能早于生效日期"] });
      return;
    }
    const btn = document.getElementById("saveBtn");
    btn.disabled = true;
    try {
      const res = await App.postForm("/api/cards/save/", new FormData(form));
      if (res.status) {
        modal.hide();
        App.toast(res.data.message || "保存成功");
        load(state.page);
      } else {
        App.showErrors(form, res.errors);
        App.toast(res.error || "保存失败", "error");
      }
    } catch (err) {
      App.toast("保存失败：" + err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });

  // 批量续费
  document.getElementById("renewBtn").addEventListener("click", function () {
    document.getElementById("renewForm").reset();
    renewModal.show();
  });
  document.getElementById("renewForm").addEventListener("submit", async function (event) {
    event.preventDefault();
    const data = new FormData(this);
    data.append("ids", Array.from(state.selected).join(","));
    const res = await App.postForm("/api/cards/renew/", data);
    if (!res.status) { App.toast(res.error, "error"); return; }
    renewModal.hide();
    App.toast(res.data.message);
    state.selected.clear();
    load(state.page);
  });

  // 批量延期
  document.getElementById("extendBtn").addEventListener("click", function () {
    extendModal.show();
  });
  document.getElementById("extendForm").addEventListener("submit", async function (event) {
    event.preventDefault();
    const data = new FormData(this);
    data.append("ids", Array.from(state.selected).join(","));
    const res = await App.postForm("/api/cards/extend/", data);
    if (!res.status) { App.toast(res.error, "error"); return; }
    extendModal.hide();
    App.toast(res.data.message);
    state.selected.clear();
    load(state.page);
  });

  // 到期提醒推送
  document.getElementById("remindBtn").addEventListener("click", async function () {
    const res = await App.post("/api/cards/remind/", {});
    if (res.status) { App.toast(res.data.message); }
    else { App.toast(res.error, "error"); }
  });

  document.getElementById("importBtn").addEventListener("click", function () {
    document.getElementById("importForm").reset();
    document.getElementById("importResult").classList.add("d-none");
    importModal.show();
  });

  document.getElementById("importForm").addEventListener("submit", async function (event) {
    event.preventDefault();
    const btn = document.getElementById("importSubmitBtn");
    btn.disabled = true;
    btn.textContent = "导入中…";
    try {
      const res = await App.postForm("/api/cards/import/", new FormData(this));
      const box = document.getElementById("importResult");
      box.classList.remove("d-none");
      if (!res.status) {
        box.innerHTML = '<div class="alert alert-danger py-2 mb-0">' + App.escape(res.error) + "</div>";
        return;
      }
      const data = res.data;
      let html = '<div class="alert alert-success py-2">' + App.escape(data.message) + "</div>";
      if (data.errors && data.errors.length) {
        html += '<div class="small text-danger">部分失败明细：</div><ul class="small text-danger mb-0">' +
          data.errors.map(function (item) {
            return "<li>第 " + item.line + " 行 " + App.escape(item.plate || "-") + "：" + App.escape(item.reason) + "</li>";
          }).join("") + "</ul>";
      }
      box.innerHTML = html;
      load(1);
    } catch (err) {
      App.toast("导入失败：" + err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "开始导入";
    }
  });

  load(1);
})();