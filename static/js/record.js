/* 停车记录：筛选、分页、详情、导出、批量作废 */
(function () {
  "use strict";

  const state = { page: 1, rows: {}, filters: {} };
  const body = document.getElementById("tableBody");
  const isAdmin = window.IS_ADMIN === true || window.IS_ADMIN === "true";

  function readFilters() {
    state.filters = {
      plate: document.getElementById("plateInput").value.trim(),
      status: document.getElementById("statusSelect").value,
      start: document.getElementById("startInput").value,
      end: document.getElementById("endInput").value
    };
    return state.filters;
  }

  function rowHtml(item) {
    const check = isAdmin
      ? '<td><input type="checkbox" class="row-check" value="' + item.id + '"></td>' : "";
    const confidence = item.exit_time ? item.exit_confidence : item.entry_confidence;
    return "<tr>" + check +
      "<td>" + App.plate(item.plate_no) + "</td>" +
      "<td>" + App.escape(item.owner_name || "-") + "</td>" +
      "<td class='small'>" + (item.entry_time || "-") + "</td>" +
      "<td class='small'>" + (item.exit_time || '<span class="text-success">在场</span>') + "</td>" +
      "<td>" + (item.duration_text || "-") + "</td>" +
      "<td class='text-danger fw-semibold'>" + item.amount + "</td>" +
      "<td>" + App.statusBadge(item.status, item.status_display) + "</td>" +
      "<td class='small'>" + (confidence === null || confidence === undefined ? "-" : Number(confidence).toFixed(2)) + "</td>" +
      "<td class='small'>" + App.escape(item.operator || "-") + "</td>" +
      '<td class="text-end table-actions"><button class="btn btn-outline-primary btn-sm" data-detail="' + item.id + '">详情</button>' +
      (isAdmin ? '<button class="btn btn-outline-warning btn-sm" data-correct="' + item.id + '">纠错</button>' : "") +
      "</td>" +
      "</tr>";
  }

  async function load(page) {
    state.page = page || 1;
    body.innerHTML = '<tr><td colspan="11" class="text-center text-muted py-4">加载中…</td></tr>';
    try {
      const params = Object.assign({ page: state.page }, state.filters);
      const res = await App.get("/api/records/", params);
      if (!res.status) { App.toast(res.error, "error"); return; }
      const data = res.data;
      state.rows = {};
      data.results.forEach(function (item) { state.rows[item.id] = item; });
      body.innerHTML = data.results.length
        ? data.results.map(rowHtml).join("")
        : '<tr><td colspan="11" class="empty-state">没有符合条件的记录</td></tr>';
      App.renderPagination(document.getElementById("pagination"), data, load);
      bindDetail();
      updateVoidButton();
    } catch (err) {
      App.toast("加载失败：" + err.message, "error");
    }
  }

  function bindDetail() {
    body.querySelectorAll("[data-detail]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        showDetail(state.rows[this.getAttribute("data-detail")]);
      });
    });
    body.querySelectorAll(".row-check").forEach(function (box) {
      box.addEventListener("change", updateVoidButton);
    });
    body.querySelectorAll("[data-correct]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        correctPlate(state.rows[this.getAttribute("data-correct")]);
      });
    });
  }

  async function correctPlate(item) {
    const plate = window.prompt(
      "把车牌 " + item.plate_no + " 改成（若该车已有在场记录，两条记录会自动合并）：",
      item.plate_no);
    if (!plate || plate.trim().toUpperCase() === item.plate_no) { return; }
    const data = new URLSearchParams({ plate_no: plate.trim().toUpperCase() });
    const res = await App.postForm("/api/records/" + item.id + "/correct/", data);
    if (!res.status) { App.toast(res.error, "error"); return; }
    App.toast(res.data.message);
    load(state.page);
  }

  function updateVoidButton() {
    const btn = document.getElementById("voidBtn");
    if (!btn) { return; }
    const checked = body.querySelectorAll(".row-check:checked").length;
    btn.disabled = checked === 0;
    btn.textContent = checked ? "批量作废（" + checked + "）" : "批量作废";
  }

  function showDetail(item) {
    const images = [item.entry_image ? ["入场抓拍", item.entry_image] : null,
      item.exit_image ? ["出场抓拍", item.exit_image] : null].filter(Boolean);
    document.getElementById("detailBody").innerHTML =
      '<div class="row g-3">' +
        '<div class="col-md-6"><div class="text-muted small">车牌号</div><div class="h5">' +
          App.plate(item.plate_no) + "</div>" +
          '<div class="text-muted small mt-2">状态</div><div>' + App.statusBadge(item.status, item.status_display) + "</div>" +
          '<div class="text-muted small mt-2">入场时间</div><div>' + (item.entry_time || "-") + "</div>" +
          '<div class="text-muted small mt-2">出场时间</div><div>' + (item.exit_time || "未出场") + "</div>" +
          '<div class="text-muted small mt-2">停车时长</div><div>' + (item.duration_text || "-") + "</div>" +
          '<div class="text-muted small mt-2">应收金额</div><div class="h5 text-danger">' + item.amount + " 元</div>" +
        "</div>" +
        '<div class="col-md-6"><div class="text-muted small">计费规则版本</div>' +
          '<div class="small mb-2">' + (App.escape(item.rule_name) || "（未记录，历史数据）") + "</div>" +
          '<div class="text-muted small">计费明细</div>' +
          '<div class="small border rounded p-2 bg-light mt-1" style="line-height:1.7;">' +
          (App.escape(item.billing_detail) || "尚未结算") + "</div>" +
          '<div class="text-muted small mt-2">入口置信度 / 出口置信度</div>' +
          "<div class='small'>" + (item.entry_confidence || "-") + " / " + (item.exit_confidence || "-") + "</div>" +
          '<div class="text-muted small mt-2">录入来源 / 操作员</div>' +
          "<div class='small'>" + App.escape(item.source_display) + " · " + App.escape(item.operator || "-") + "</div>" +
        "</div>" +
        (images.length ? '<div class="col-12"><div class="row g-2">' + images.map(function (pair) {
          return '<div class="col-6"><div class="text-muted small mb-1">' + pair[0] + "</div>" +
            '<img src="' + App.escape(pair[1]) + '" class="img-fluid rounded" alt="' + pair[0] + '"></div>';
        }).join("") + "</div></div>" : "") +
      "</div>";
    bootstrap.Modal.getOrCreateInstance(document.getElementById("detailModal")).show();
  }

  document.getElementById("searchBtn").addEventListener("click", function () {
    readFilters();
    load(1);
  });
  ["plateInput", "startInput", "endInput"].forEach(function (id) {
    document.getElementById(id).addEventListener("keydown", function (event) {
      if (event.key === "Enter") { event.preventDefault(); readFilters(); load(1); }
    });
  });
  document.getElementById("resetBtn").addEventListener("click", function () {
    ["plateInput", "startInput", "endInput"].forEach(function (id) {
      document.getElementById(id).value = "";
    });
    document.getElementById("statusSelect").value = "";
    readFilters();
    load(1);
  });

  const checkAll = document.getElementById("checkAll");
  if (checkAll) {
    checkAll.addEventListener("change", function () {
      body.querySelectorAll(".row-check").forEach(function (box) { box.checked = checkAll.checked; });
      updateVoidButton();
    });
  }

  const exportBtn = document.getElementById("exportBtn");
  if (exportBtn) {
    exportBtn.addEventListener("click", function () {
      const params = new URLSearchParams();
      Object.keys(state.filters).forEach(function (key) {
        if (state.filters[key]) { params.append(key, state.filters[key]); }
      });
      window.location.href = "/records/export/?" + params.toString();
    });
  }

  const voidBtn = document.getElementById("voidBtn");
  if (voidBtn) {
    voidBtn.addEventListener("click", async function () {
      const ids = Array.from(body.querySelectorAll(".row-check:checked")).map(function (b) { return b.value; });
      if (!ids.length) { return; }
      const ok = await App.confirm("确定作废选中的 " + ids.length + " 条记录？作废后台账状态变为异常。", "批量作废");
      if (!ok) { return; }
      const formData = new FormData();
      ids.forEach(function (id) { formData.append("ids", id); });
      formData.append("reason", "管理员批量作废");
      const res = await App.postForm("/api/records/void/", formData);
      if (res.status) { App.toast(res.data.message); load(state.page); }
      else { App.toast(res.error, "error"); }
    });
  }

  readFilters();
  load(1);
})();