/* 黑白名单与免费用车 */
(function () {
  "use strict";

  const state = { rows: {}, page: 1 };
  const body = document.getElementById("tableBody");
  const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("editModal"));
  const addModal = bootstrap.Modal.getOrCreateInstance(document.getElementById("addModal"));

  function rowHtml(item) {
    const status = item.is_blacklisted
      ? '<span class="badge badge-anomaly">黑名单</span>'
      : '<span class="badge badge-soft">正常</span>';
    const free = item.free_type && item.free_type !== "none"
      ? '<span class="badge badge-paid">' + App.escape(item.free_type_display) + "</span>"
      : '<span class="text-muted small">-</span>';
    return "<tr>" +
      "<td>" + App.plate(item.plate_no) + "</td>" +
      "<td>" + App.escape(item.owner_name || "-") + "</td>" +
      "<td>" + status + "</td>" +
      "<td>" + App.escape(item.blacklist_reason || "-") + "</td>" +
      "<td>" + free + "</td>" +
      "<td>" + App.escape(item.free_reason || "-") + "</td>" +
      '<td class="text-end"><button class="btn btn-outline-primary btn-sm" data-edit="' + item.id + '">设置</button></td>' +
      "</tr>";
  }

  async function load(page) {
    state.page = page || 1;
    const res = await App.get("/api/blacklist/", {
      q: document.getElementById("searchInput").value.trim(),
      kind: document.getElementById("kindSelect").value,
      page: state.page,
    });
    if (!res.status) { App.toast(res.error, "error"); return; }
    state.rows = {};
    res.data.results.forEach(function (item) { state.rows[item.id] = item; });
    body.innerHTML = res.data.results.length
      ? res.data.results.map(rowHtml).join("")
      : '<tr><td colspan="7" class="empty-state">暂无数据</td></tr>';
    document.getElementById("totalText").textContent =
      "共 " + res.data.total + " 条 · 黑名单 " + res.data.black_total + " · 免费 " + res.data.free_total;
    App.renderPagination(document.getElementById("pagination"), res.data, load);
    body.querySelectorAll("[data-edit]").forEach(function (btn) {
      btn.addEventListener("click", function () { openModal(state.rows[this.getAttribute("data-edit")]); });
    });
  }

  function openModal(item) {
    document.getElementById("vehicleId").value = item.id;
    document.getElementById("plateText").textContent = item.plate_no;
    document.getElementById("blackCheck").checked = item.is_blacklisted;
    document.querySelector("[name=blacklist_reason]").value = item.blacklist_reason || "";
    document.getElementById("freeType").value = item.free_type || "none";
    document.querySelector("[name=free_reason]").value = item.free_reason || "";
    modal.show();
  }

  document.getElementById("editForm").addEventListener("submit", async function (event) {
    event.preventDefault();
    const data = new FormData(this);
    data.set("is_blacklisted", document.getElementById("blackCheck").checked ? "1" : "0");
    const res = await App.postForm("/api/blacklist/save/", data);
    if (!res.status) { App.toast(res.error, "error"); return; }
    modal.hide();
    App.toast("已保存");
    load(state.page);
  });

  document.getElementById("addBlackBtn").addEventListener("click", function () {
    document.getElementById("addForm").reset();
    addModal.show();
  });
  document.getElementById("addForm").addEventListener("submit", async function (event) {
    event.preventDefault();
    const res = await App.postForm("/api/blacklist/add/", new FormData(this));
    if (!res.status) { App.toast(res.error, "error"); return; }
    addModal.hide();
    App.toast(res.data.message);
    load(1);
  });

  document.getElementById("searchBtn").addEventListener("click", function () { load(1); });
  document.getElementById("resetBtn").addEventListener("click", function () {
    document.getElementById("searchInput").value = "";
    document.getElementById("kindSelect").value = "";
    load(1);
  });

  load(1);
})();