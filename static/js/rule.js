/* 计费规则维护（版本化） */
(function () {
  "use strict";

  const body = document.getElementById("tableBody");
  const form = document.getElementById("ruleForm");
  const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("ruleModal"));
  let rows = {};

  function rowHtml(item) {
    return "<tr>" +
      "<td>" + App.escape(item.name) + "</td>" +
      "<td>" + (item.version ? '<span class="badge badge-soft">' + App.escape(item.version) + "</span>" : "-") + "</td>" +
      "<td class=\"small\">" + item.effective_from + "</td>" +
      "<td>" + item.free_minutes + " 分钟</td>" +
      "<td>" + item.first_period_minutes + " 分钟 / " + item.first_period_price + " 元</td>" +
      "<td>" + item.unit_price_per_hour + " 元/小时（" + item.unit_minutes + " 分钟）</td>" +
      "<td>" + item.daily_cap + " 元</td>" +
      "<td>" + item.used_count + " 笔</td>" +
      "<td>" + (item.is_active ? '<span class="badge badge-in">启用中</span>'
        : '<span class="badge badge-soft">未启用</span>') + "</td>" +
      '<td class="text-end table-actions">' +
      '<button class="btn btn-outline-primary btn-sm" data-edit="' + item.id + '">改价</button>' +
      (item.is_active ? "" : '<button class="btn btn-outline-success btn-sm" data-activate="' + item.id + '">启用</button>') +
      "</td></tr>";
  }

  async function load() {
    const res = await App.get("/api/rules/");
    if (!res.status) { App.toast(res.error, "error"); return; }
    document.getElementById("activeRuleText").textContent = "当前生效：" + res.data.active_rule;
    rows = {};
    res.data.results.forEach(function (item) { rows[item.id] = item; });
    body.innerHTML = res.data.results.length ? res.data.results.map(rowHtml).join("")
      : '<tr><td colspan="10" class="empty-state">暂无规则</td></tr>';

    body.querySelectorAll("[data-edit]").forEach(function (btn) {
      btn.addEventListener("click", function () { openModal(rows[this.getAttribute("data-edit")]); });
    });
    body.querySelectorAll("[data-activate]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const res2 = await App.post("/api/rules/" + this.getAttribute("data-activate") + "/activate/", {});
        if (res2.status) { App.toast(res2.data.message); load(); }
        else { App.toast(res2.error, "error"); }
      });
    });
  }

  function localNow() {
    const date = new Date();
    date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
    return date.toISOString().slice(0, 16);
  }

  function openModal(item) {
    form.reset();
    App.clearErrors(form);
    document.getElementById("ruleId").value = item ? item.id : "";
    document.getElementById("modalTitle").textContent = item ? "修改计费规则（生成新版本）" : "新增计费规则版本";
    document.getElementById("versionTip").classList.toggle("d-none", !(item && item.used_count));
    document.getElementById("effectiveFrom").value = item
      ? item.effective_from.replace(" ", "T") : localNow();
    if (item) {
      form.name.value = item.name;
      form.version.value = item.version || "";
      form.free_minutes.value = item.free_minutes;
      form.first_period_minutes.value = item.first_period_minutes;
      form.first_period_price.value = item.first_period_price;
      form.unit_price_per_hour.value = item.unit_price_per_hour;
      form.unit_minutes.value = item.unit_minutes;
      form.daily_cap.value = item.daily_cap;
      document.getElementById("isActive").checked = item.is_active;
    } else {
      form.version.value = "";
      document.getElementById("isActive").checked = true;
    }
    modal.show();
  }

  document.getElementById("addBtn").addEventListener("click", function () { openModal(null); });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    App.clearErrors(form);
    const data = new FormData(form);
    data.set("is_active", document.getElementById("isActive").checked ? "on" : "");
    const btn = document.getElementById("saveBtn");
    btn.disabled = true;
    try {
      const res = await App.postForm("/api/rules/save/", data);
      if (res.status) { modal.hide(); App.toast(res.data.message); load(); }
      else {
        App.showErrors(form, res.errors);
        App.toast(res.error, "error");
      }
    } finally {
      btn.disabled = false;
    }
  });

  load();
})();