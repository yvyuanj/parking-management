/* 操作日志列表 */
(function () {
  "use strict";

  const body = document.getElementById("tableBody");
  let query = "";

  async function load(page) {
    body.innerHTML = '<tr><td colspan="6" class="text-center text-muted py-4">加载中…</td></tr>';
    try {
      const res = await App.get("/api/logs/", { q: query, page: page || 1 });
      if (!res.status) { App.toast(res.error, "error"); return; }
      const data = res.data;
      body.innerHTML = data.results.length ? data.results.map(function (item) {
        return "<tr><td class='small'>" + item.created_at + "</td><td>" + App.escape(item.user) +
          "</td><td>" + App.escape(item.action) + "</td><td>" + App.escape(item.target || "-") +
          "</td><td class='small text-muted'>" + App.escape(item.detail || "-") +
          "</td><td class='small'>" + App.escape(item.ip || "-") + "</td></tr>";
      }).join("") : '<tr><td colspan="6" class="empty-state">暂无日志</td></tr>';
      document.getElementById("totalText").textContent = "共 " + data.total + " 条";
      App.renderPagination(document.getElementById("pagination"), data, load);
    } catch (err) {
      App.toast("加载失败：" + err.message, "error");
    }
  }

  document.getElementById("searchBtn").addEventListener("click", function () {
    query = document.getElementById("searchInput").value.trim();
    load(1);
  });
  document.getElementById("searchInput").addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); document.getElementById("searchBtn").click(); }
  });
  document.getElementById("resetBtn").addEventListener("click", function () {
    document.getElementById("searchInput").value = "";
    query = "";
    load(1);
  });

  load(1);
})();