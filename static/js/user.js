/* 用户与权限：列表、新增/编辑、重置密码、启停用 */
(function () {
  "use strict";

  const state = { rows: {}, modules: [] };
  const body = document.getElementById("tableBody");
  const form = document.getElementById("userForm");
  const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("userModal"));
  const permissionBox = document.getElementById("permissionBox");

  function rowHtml(item) {
    const perms = item.role === "admin" ? "全部" : (item.permissions.length + " 项");
    return "<tr>" +
      "<td><b>" + App.escape(item.username) + "</b>" + (item.is_superuser ? ' <span class="badge badge-soft">超管</span>' : "") + "</td>" +
      "<td>" + App.escape(item.name) + "</td>" +
      '<td><span class="badge ' + (item.role === "admin" ? "badge-monthly" : "badge-soft") + '">' + item.role_display + "</span></td>" +
      "<td>" + App.escape(item.phone || "-") + "</td>" +
      "<td>" + perms + "</td>" +
      '<td><span class="badge ' + (item.is_active ? "badge-paid" : "badge-anomaly") + '">' +
        (item.is_active ? "启用" : "停用") + "</span></td>" +
      "<td>" + (item.last_login || "-") + "</td>" +
      '<td class="text-end table-actions">' +
      '<button class="btn btn-outline-primary btn-sm" data-edit="' + item.id + '">编辑</button>' +
      '<button class="btn btn-outline-secondary btn-sm" data-reset="' + item.id + '">重置密码</button>' +
      '<button class="btn btn-outline-' + (item.is_active ? "danger" : "success") +
        ' btn-sm" data-toggle="' + item.id + '">' + (item.is_active ? "停用" : "启用") + "</button>" +
      "</td></tr>";
  }

  async function load() {
    const res = await App.get("/api/users/", {
      q: document.getElementById("searchInput").value.trim(),
      role: document.getElementById("roleSelect").value,
    });
    if (!res.status) { App.toast(res.error, "error"); return; }
    state.rows = {};
    res.data.results.forEach(function (item) { state.rows[item.id] = item; });
    state.modules = res.data.modules || state.modules;
    renderPermissions();
    body.innerHTML = res.data.results.length
      ? res.data.results.map(rowHtml).join("")
      : '<tr><td colspan="8" class="empty-state">暂无用户</td></tr>';
    document.getElementById("totalText").textContent = "共 " + res.data.total + " 个账号";
    bindActions();
  }

  function renderPermissions() {
    permissionBox.innerHTML = state.modules.map(function (item) {
      const code = item[0], label = item[1];
      return '<div class="col-md-3 col-6"><div class="form-check">' +
        '<input class="form-check-input" type="checkbox" name="permissions" value="' + code + '" id="perm-' + code + '">' +
        '<label class="form-check-label" for="perm-' + code + '">' + label + "</label></div></div>";
    }).join("");
  }

  function bindActions() {
    body.querySelectorAll("[data-edit]").forEach(function (btn) {
      btn.addEventListener("click", function () { openModal(state.rows[this.getAttribute("data-edit")]); });
    });
    body.querySelectorAll("[data-reset]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const item = state.rows[this.getAttribute("data-reset")];
        const password = window.prompt("给「" + item.username + "」设置新密码（至少 6 位）");
        if (!password) { return; }
        const res = await App.postForm("/api/users/" + item.id + "/reset-password/",
          new URLSearchParams({ password: password }));
        res.status ? App.toast(res.data.message) : App.toast(res.error, "error");
      });
    });
    body.querySelectorAll("[data-toggle]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const item = state.rows[this.getAttribute("data-toggle")];
        const sure = await App.confirm(
          (item.is_active ? "确定停用" : "确定启用") + "「" + item.username + "」？", "账号状态");
        if (!sure) { return; }
        const res = await App.post("/api/users/" + item.id + "/toggle/", {});
        if (res.status) { App.toast(res.data.message); load(); }
        else { App.toast(res.error, "error"); }
      });
    });
  }

  function openModal(item) {
    form.reset();
    App.clearErrors(form);
    document.getElementById("userId").value = item ? item.id : "";
    document.getElementById("modalTitle").textContent = item ? "编辑用户" : "新增用户";
    document.getElementById("pwdLabel").innerHTML = item ? "重置密码（留空不改）" : '初始密码 <span class="text-danger">*</span>';
    form.querySelector("[name=username]").readOnly = Boolean(item);
    permissionBox.querySelectorAll("input").forEach(function (box) { box.checked = false; });

    if (item) {
      form.username.value = item.username;
      form.name.value = item.name === item.username ? "" : item.name;
      form.role.value = item.role;
      form.phone.value = item.phone || "";
      document.getElementById("activeCheck").checked = item.is_active;
      item.permissions.forEach(function (code) {
        const box = permissionBox.querySelector('[value="' + code + '"]');
        if (box) { box.checked = true; }
      });
    } else {
      document.getElementById("activeCheck").checked = true;
      ["dashboard", "gate", "records", "find", "messages"].forEach(function (code) {
        const box = permissionBox.querySelector('[value="' + code + '"]');
        if (box) { box.checked = true; }
      });
    }
    modal.show();
  }

  document.getElementById("addBtn").addEventListener("click", function () { openModal(null); });
  document.getElementById("searchBtn").addEventListener("click", load);
  document.getElementById("searchInput").addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); load(); }
  });
  document.getElementById("resetBtn").addEventListener("click", function () {
    document.getElementById("searchInput").value = "";
    document.getElementById("roleSelect").value = "";
    load();
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    App.clearErrors(form);
    const isNew = !document.getElementById("userId").value;
    if (isNew && (form.password.value || "").length < 6) {
      App.showErrors(form, { password: ["初始密码至少 6 位"] });
      return;
    }
    const data = new FormData(form);
    data.set("is_active", document.getElementById("activeCheck").checked ? "1" : "0");
    const btn = document.getElementById("saveBtn");
    btn.disabled = true;
    try {
      const res = await App.postForm("/api/users/save/", data);
      if (res.status) {
        modal.hide();
        App.toast(res.data.message || "保存成功");
        load();
      } else {
        App.showErrors(form, res.errors);
        App.toast(res.error || "保存失败", "error");
      }
    } finally {
      btn.disabled = false;
    }
  });

  load();
})();