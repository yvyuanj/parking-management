/* 车辆档案：搜索、分页、弹窗新增/编辑、异步删除 */
(function () {
  "use strict";

  const state = { page: 1, query: "", rows: {} };
  const body = document.getElementById("tableBody");
  const form = document.getElementById("vehicleForm");
  const modalEl = document.getElementById("vehicleModal");
  const modal = bootstrap.Modal.getOrCreateInstance(modalEl);

  function rowHtml(item) {
    const photo = item.photo
      ? '<img src="' + App.escape(item.photo) + '" alt="车辆照片" style="width:52px;height:38px;object-fit:cover;border-radius:6px;">'
      : '<span class="text-muted small">无</span>';
    return "<tr>" +
      "<td>" + App.plate(item.plate_no) + "</td>" +
      "<td>" + App.escape(item.owner_name) + "</td>" +
      "<td>" + App.escape(item.phone) + "</td>" +
      "<td>" + App.escape(item.vehicle_type_display) + "</td>" +
      "<td>" + (item.has_card ? '<span class="badge badge-monthly">月卡有效</span>'
        : '<span class="text-muted small">-</span>') + "</td>" +
      "<td>" + photo + "</td>" +
      "<td>" + (item.status === "active"
        ? '<span class="badge badge-in">正常</span>'
        : '<span class="badge badge-anomaly">停用</span>') + "</td>" +
      '<td class="text-end table-actions">' +
      '<button class="btn btn-outline-primary btn-sm" data-edit="' + item.id + '">编辑</button>' +
      '<button class="btn btn-outline-danger btn-sm" data-del="' + item.id + '">删除</button>' +
      "</td></tr>";
  }

  async function load(page) {
    state.page = page || 1;
    body.innerHTML = '<tr><td colspan="8" class="text-center text-muted py-4">加载中…</td></tr>';
    try {
      const res = await App.get("/api/vehicles/", { q: state.query, page: state.page });
      if (!res.status) { App.toast(res.error, "error"); return; }
      const data = res.data;
      state.rows = {};
      data.results.forEach(function (item) { state.rows[item.id] = item; });
      body.innerHTML = data.results.length
        ? data.results.map(rowHtml).join("")
        : '<tr><td colspan="8" class="empty-state">没有符合条件的车辆</td></tr>';
      document.getElementById("totalText").textContent = "共 " + data.total + " 辆";
      App.renderPagination(document.getElementById("pagination"), data, load);
      bindRowActions();
    } catch (err) {
      App.toast("加载失败：" + err.message, "error");
    }
  }

  function bindRowActions() {
    body.querySelectorAll("[data-edit]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        openModal(state.rows[this.getAttribute("data-edit")]);
      });
    });
    body.querySelectorAll("[data-del]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const item = state.rows[this.getAttribute("data-del")];
        const ok = await App.confirm("确定删除车辆「" + item.plate_no + "」？删除后其月卡将一并移除。", "删除确认");
        if (!ok) { return; }
        const res = await App.post("/api/vehicles/" + item.id + "/delete/", {});
        if (res.status) {
          App.toast("删除成功");
          load(state.page);
        } else {
          App.toast(res.error, "error");
        }
      });
    });
  }

  function openModal(item) {
    form.reset();
    App.clearErrors(form);
    document.getElementById("vehicleId").value = item ? item.id : "";
    document.getElementById("modalTitle").textContent = item ? "编辑车辆" : "新增车辆";
    document.getElementById("plateHint").textContent = item ? "车牌号不可重复" : "支持新能源 6 位车牌";
    document.getElementById("photoHint").textContent = item && item.photo ? "已有照片，重新选择可替换" : "";
    if (item) {
      form.plate_no.value = item.plate_no;
      form.owner_name.value = item.owner_name;
      form.phone.value = item.phone;
      form.vehicle_type.value = item.vehicle_type;
      form.status.value = item.status;
      form.remark.value = item.remark || "";
      form.free_type.value = item.free_type || "none";
      form.free_reason.value = item.free_reason || "";
      form.blacklist_reason.value = item.blacklist_reason || "";
      document.getElementById("blackCheck").checked = Boolean(item.is_blacklisted);
    } else {
      form.free_type.value = "none";
      document.getElementById("blackCheck").checked = false;
    }
    modal.show();
  }

  document.getElementById("addBtn").addEventListener("click", function () { openModal(null); });

  document.getElementById("searchBtn").addEventListener("click", function () {
    state.query = document.getElementById("searchInput").value.trim();
    load(1);
  });
  document.getElementById("searchInput").addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      document.getElementById("searchBtn").click();
    }
  });
  document.getElementById("resetBtn").addEventListener("click", function () {
    document.getElementById("searchInput").value = "";
    state.query = "";
    load(1);
  });

  document.getElementById("plateNo").addEventListener("input", function () {
    const value = this.value.toUpperCase().replace(/\s/g, "");
    this.value = value;
    const valid = /^[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领][A-HJ-NP-Z][A-HJ-NP-Z0-9]{4,6}$/.test(value);
    this.classList.toggle("is-valid", valid && value.length >= 7);
    this.classList.toggle("is-invalid", value.length >= 7 && !valid);
    document.getElementById("plateHint").textContent = value.length >= 7 && !valid
      ? "车牌格式可能不正确，请核对省份简称与字母" : "支持新能源 6 位车牌";
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    App.clearErrors(form);
    const btn = document.getElementById("saveBtn");
    btn.disabled = true;
    try {
      const res = await App.postForm("/api/vehicles/save/", new FormData(form));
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

  load(1);
})();