/* 异常台账：筛选、处理 */
(function () {
  "use strict";

  const state = { page: 1, rows: {}, filters: {} };
  const body = document.getElementById("tableBody");
  const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("handleModal"));

  function readFilters() {
    state.filters = {
      plate: document.getElementById("plateInput").value.trim(),
      type: document.getElementById("typeSelect").value,
      handled: document.getElementById("stateSelect").value
    };
    return state.filters;
  }

  function rowHtml(item) {
    const badge = item.handled ? "badge-in" : "badge-anomaly";
    return "<tr>" +
      "<td>" + App.plate(item.plate_no || "-") + "</td>" +
      '<td><span class="badge badge-soft">' + App.escape(item.type_display) + "</span></td>" +
      '<td class="small" style="max-width:320px;">' + App.escape(item.description) +
        (item.repeat_count > 1 ? ' <span class="badge badge-anomaly">×' + item.repeat_count + "</span>" : "") +
        "</td>" +
      '<td class="small">' + item.created_at + "</td>" +
      '<td><span class="badge ' + badge + '">' + (item.handled ? "已处理" : "待处理") + "</span></td>" +
      "<td class='small'>" + App.escape(item.handler || "-") + "</td>" +
      "<td class='small'>" + (item.handled_at || "-") + "</td>" +
      '<td class="text-end">' +
      (item.handled ? '<span class="text-muted small">' + App.escape(item.handle_note || "已完成") + "</span>"
        : '<button class="btn btn-outline-primary btn-sm" data-handle="' + item.id + '">处理</button>') +
      "</td></tr>";
  }

  async function load(page) {
    state.page = page || 1;
    body.innerHTML = '<tr><td colspan="8" class="text-center text-muted py-4">加载中…</td></tr>';
    try {
      const res = await App.get("/api/anomalies/", Object.assign({ page: state.page }, state.filters));
      if (!res.status) { App.toast(res.error, "error"); return; }
      const data = res.data;
      state.rows = {};
      data.results.forEach(function (item) { state.rows[item.id] = item; });
      body.innerHTML = data.results.length
        ? data.results.map(rowHtml).join("")
        : '<tr><td colspan="8" class="empty-state">暂无异常记录</td></tr>';
      document.getElementById("pendingBadge").textContent = "待处理 " + data.pending + " 条";
      App.renderPagination(document.getElementById("pagination"), data, load);
      body.querySelectorAll("[data-handle]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          const item = state.rows[this.getAttribute("data-handle")];
          document.getElementById("anomalyId").value = item.id;
          document.getElementById("handleNote").value = "";
          document.getElementById("anomalyInfo").innerHTML =
            "<strong>" + App.escape(item.plate_no) + "</strong> · " + App.escape(item.type_display) +
            "<br><span class='text-muted'>" + App.escape(item.description) + "</span>";
          modal.show();
        });
      });
    } catch (err) {
      App.toast("加载失败：" + err.message, "error");
    }
  }

  document.getElementById("searchBtn").addEventListener("click", function () { readFilters(); load(1); });
  document.getElementById("resetBtn").addEventListener("click", function () {
    document.getElementById("plateInput").value = "";
    document.getElementById("typeSelect").value = "";
    document.getElementById("stateSelect").value = "";
    readFilters();
    load(1);
  });
  document.getElementById("plateInput").addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); readFilters(); load(1); }
  });

  document.getElementById("handleForm").addEventListener("submit", async function (event) {
    event.preventDefault();
    const id = document.getElementById("anomalyId").value;
    const formData = new FormData();
    formData.append("note", document.getElementById("handleNote").value.trim());
    const res = await App.postForm("/api/anomalies/" + id + "/handle/", formData);
    if (res.status) {
      modal.hide();
      App.toast("已标记处理");
      load(state.page);
    } else {
      App.toast(res.error, "error");
    }
  });

  readFilters();
  load(1);
})();