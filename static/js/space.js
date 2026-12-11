/* 车位图：状态展示与维修切换 */
(function () {
  "use strict";

  const grid = document.getElementById("spaceGrid");

  async function load() {
    try {
      const res = await App.get("/api/spaces/");
      if (!res.status) { App.toast(res.error, "error"); return; }
      const data = res.data;
      if (!data.lot) {
        grid.innerHTML = '<div class="text-muted">尚未初始化停车场信息</div>';
        return;
      }
      document.getElementById("lotInfo").textContent =
        data.lot.name + " · " + data.lot.address + " · 共 " + data.lot.total_spaces + " 个车位";
      document.getElementById("freeBadge").textContent = "空闲 " + data.summary.free;
      document.getElementById("usedBadge").textContent = "占用 " + data.summary.used;
      document.getElementById("repairBadge").textContent = "维修 " + data.summary.repair;
      grid.innerHTML = data.spaces.map(function (item) {
        return '<div class="space-cell ' + item.status + '" data-id="' + item.id + '">' +
          '<span class="code">' + App.escape(item.code) + "</span>" +
          "<span>" + (item.plate_no ? App.escape(item.plate_no) : item.status_display) + "</span>" +
          "</div>";
      }).join("");
      grid.querySelectorAll(".space-cell").forEach(function (cell) {
        cell.addEventListener("click", function () { toggle(this.getAttribute("data-id")); });
      });
    } catch (err) {
      App.toast("加载失败：" + err.message, "error");
    }
  }

  async function toggle(id) {
    const res = await App.post("/api/spaces/" + id + "/toggle/", {});
    if (res.status) { load(); } else { App.toast(res.error, "error"); }
  }

  load();
})();