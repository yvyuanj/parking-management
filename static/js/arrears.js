/* 欠费逃费清单：列表 + 补缴 */
(function () {
  "use strict";

  const state = { rows: {}, page: 1 };
  const body = document.getElementById("tableBody");

  function rowHtml(item) {
    return "<tr>" +
      "<td>" + App.plate(item.plate_no) + "</td>" +
      "<td>" + App.escape(item.owner_name || "-") + "</td>" +
      "<td>" + item.entry_time + "</td>" +
      "<td>" + (item.exit_time || "-") + "</td>" +
      "<td>" + item.duration_text + "</td>" +
      '<td class="text-danger fw-semibold">' + item.amount + "</td>" +
      "<td>" + (item.blacklisted ? '<span class="badge badge-anomaly">已拉黑</span>'
        : '<span class="badge badge-soft">未拉黑</span>') + "</td>" +
      '<td class="text-end"><button class="btn btn-success btn-sm" data-settle="' + item.id + '">补缴</button></td>' +
      "</tr>";
  }

  async function load(page) {
    state.page = page || 1;
    const res = await App.get("/api/arrears/", {
      q: document.getElementById("searchInput").value.trim(),
      page: state.page,
    });
    if (!res.status) { App.toast(res.error, "error"); return; }
    state.rows = {};
    res.data.results.forEach(function (item) { state.rows[item.id] = item; });
    body.innerHTML = res.data.results.length
      ? res.data.results.map(rowHtml).join("")
      : '<tr><td colspan="8" class="empty-state">没有欠费记录</td></tr>';
    document.getElementById("totalCount").textContent = res.data.total;
    document.getElementById("totalAmount").textContent = res.data.total_amount.toFixed(2);
    document.getElementById("totalText").textContent = "共 " + res.data.total + " 条";
    App.renderPagination(document.getElementById("pagination"), res.data, load);
    body.querySelectorAll("[data-settle]").forEach(function (btn) {
      btn.addEventListener("click", function () { settle(state.rows[this.getAttribute("data-settle")]); });
    });
  }

  async function settle(item) {
    const sure = await App.confirm(
      "确认「" + item.plate_no + "」欠费 " + item.amount + " 元已补缴？", "补缴确认");
    if (!sure) { return; }
    const res = await App.post("/api/arrears/" + item.id + "/settle/", { note: "现金补缴" });
    if (res.status) { App.toast(res.data.message); load(state.page); }
    else { App.toast(res.error, "error"); }
  }

  document.getElementById("searchBtn").addEventListener("click", function () { load(1); });
  document.getElementById("resetBtn").addEventListener("click", function () {
    document.getElementById("searchInput").value = "";
    load(1);
  });
  load(1);
})();