/* 反向寻车：查当前车位 + 最近记录 */
(function () {
  "use strict";

  const box = document.getElementById("resultBox");

  function render(data) {
    if (!data.parked) {
      box.innerHTML = '<div class="alert alert-warning">车辆 <b>' + App.escape(data.plate_no) +
        "</b> 当前不在场。" +
        (data.history.length ? "可参考下方最近出场记录。" : "") + "</div>" + historyHtml(data.history);
      return;
    }
    const record = data.record;
    box.innerHTML =
      '<div class="row g-3 mb-3">' +
      '<div class="col-md-6"><div class="card h-100"><div class="card-body">' +
      '<div class="text-muted small mb-1">车辆</div>' + App.plate(record.plate_no || data.plate_no) +
      '<div class="text-muted small mt-2">车主：' + App.escape(record.owner_name || "-") + "</div>" +
      "</div></div></div>" +
      '<div class="col-md-6"><div class="card h-100 border-primary"><div class="card-body text-center">' +
      '<div class="text-muted small mb-1">当前车位</div>' +
      '<div class="display-5 fw-bold text-primary">' + App.escape(record.space || "未分配") + "</div>" +
      '<div class="text-muted small">' + App.escape(record.lot || "") + "</div>" +
      "</div></div></div>" +
      '<div class="col-md-6"><div class="card h-100"><div class="card-body">' +
      '<div class="text-muted small">入场时间</div><div class="fs-5">' + record.entry_time + "</div>" +
      '<div class="text-muted small mt-2">已停 ' + record.duration_text + "</div>" +
      "</div></div></div>" +
      '<div class="col-md-6"><div class="card h-100"><div class="card-body">' +
      '<div class="text-muted small mb-2">入场抓拍</div>' +
      (record.photo
        ? '<img src="' + record.photo + '" class="img-fluid rounded" style="max-height:150px" alt="入场抓拍">'
        : '<span class="text-muted small">无抓拍</span>') +
      "</div></div></div></div>" +
      historyHtml(data.history);
  }

  function historyHtml(history) {
    if (!history || !history.length) { return ""; }
    return '<div class="card"><div class="card-header py-2 small fw-semibold">最近出场记录</div>' +
      '<div class="table-responsive"><table class="table table-sm mb-0 align-middle"><thead><tr>' +
      "<th>入场</th><th>出场</th><th>时长</th><th>金额</th><th>车位</th></tr></thead><tbody>" +
      history.map(function (item) {
        return "<tr><td>" + item.entry_time + "</td><td>" + item.exit_time + "</td><td>" +
          item.duration_text + "</td><td>" + item.amount + "</td><td>" + App.escape(item.space || "-") + "</td></tr>";
      }).join("") + "</tbody></table></div></div>";
  }

  document.getElementById("findForm").addEventListener("submit", async function (event) {
    event.preventDefault();
    const plate = document.getElementById("plateInput").value.trim().toUpperCase();
    if (!plate) { App.toast("请输入车牌号", "warn"); return; }
    box.innerHTML = '<div class="text-muted small">查询中…</div>';
    const res = await App.get("/api/find/", { plate: plate });
    if (!res.status) { box.innerHTML = ""; App.toast(res.error, "error"); return; }
    render(res.data);
  });
})();