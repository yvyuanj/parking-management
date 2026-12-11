/* 通用前端工具：Ajax 封装、提示、确认框、分页、表单错误显示 */
(function (global) {
  "use strict";

  function getCookie(name) {
    const match = document.cookie.match(new RegExp("(^|;\\s*)" + name + "=([^;]*)"));
    return match ? decodeURIComponent(match[2]) : "";
  }

  function buildQuery(params) {
    const search = new URLSearchParams();
    Object.keys(params || {}).forEach(function (key) {
      const value = params[key];
      if (value !== undefined && value !== null && value !== "") {
        search.append(key, value);
      }
    });
    const text = search.toString();
    return text ? "?" + text : "";
  }

  async function request(url, options) {
    const opts = Object.assign({ headers: {} }, options || {});
    opts.headers["X-Requested-With"] = "XMLHttpRequest";
    if (opts.method && opts.method !== "GET") {
      opts.headers["X-CSRFToken"] = getCookie("csrftoken");
    }
    const response = await fetch(url, opts);
    if (!response.ok) {
      throw new Error("请求失败（HTTP " + response.status + "）");
    }
    const payload = await response.json();
    if (payload.code === 401) {
      window.location.href = "/login/?next=" + encodeURIComponent(location.pathname);
      throw new Error("登录已失效");
    }
    return payload;
  }

  const App = {
    get: function (url, params) {
      return request(url + buildQuery(params), { method: "GET" });
    },
    post: function (url, data) {
      let body;
      const headers = {};
      if (data instanceof FormData) {
        body = data;
      } else {
        body = JSON.stringify(data || {});
        headers["Content-Type"] = "application/json";
      }
      return request(url, { method: "POST", body: body, headers: headers });
    },
    postForm: function (url, formData) {
      return request(url, { method: "POST", body: formData });
    },

    toast: function (message, type) {
      const holder = document.getElementById("toastHolder");
      if (!holder) { alert(message); return; }
      const tone = type === "error" ? "text-bg-danger"
        : type === "warn" ? "text-bg-warning" : "text-bg-success";
      const el = document.createElement("div");
      el.className = "toast align-items-center border-0 " + tone;
      el.setAttribute("role", "alert");
      el.innerHTML = '<div class="d-flex"><div class="toast-body">' +
        String(message).replace(/[<>&]/g, function (c) {
          return { "<": "&lt;", ">": "&gt;", "&": "&amp;" }[c];
        }) + '</div><button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>';
      holder.appendChild(el);
      const toast = new bootstrap.Toast(el, { delay: 2800 });
      toast.show();
      el.addEventListener("hidden.bs.toast", function () { el.remove(); });
    },

    confirm: function (message, title) {
      return new Promise(function (resolve) {
        const modalEl = document.getElementById("confirmModal");
        if (!modalEl) { resolve(window.confirm(message)); return; }
        modalEl.querySelector(".modal-title").textContent = title || "请确认";
        modalEl.querySelector(".confirm-message").textContent = message;
        const okBtn = modalEl.querySelector("[data-confirm-ok]");
        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
        let settled = false;
        const onOk = function () {
          settled = true;
          modal.hide();
          resolve(true);
        };
        const onHidden = function () {
          okBtn.removeEventListener("click", onOk);
          modalEl.removeEventListener("hidden.bs.modal", onHidden);
          if (!settled) { resolve(false); }
        };
        okBtn.addEventListener("click", onOk);
        modalEl.addEventListener("hidden.bs.modal", onHidden);
        modal.show();
      });
    },

    clearErrors: function (form) {
      form.querySelectorAll(".is-invalid").forEach(function (el) { el.classList.remove("is-invalid"); });
      form.querySelectorAll(".invalid-feedback").forEach(function (el) { el.textContent = ""; });
    },

    showErrors: function (form, errors) {
      App.clearErrors(form);
      Object.keys(errors || {}).forEach(function (field) {
        const input = form.querySelector('[name="' + field + '"]');
        if (!input) { return; }
        input.classList.add("is-invalid");
        let feedback = input.parentElement.querySelector(".invalid-feedback");
        if (!feedback) {
          feedback = document.createElement("div");
          feedback.className = "invalid-feedback";
          input.parentElement.appendChild(feedback);
        }
        feedback.textContent = Array.isArray(errors[field]) ? errors[field].join("；") : errors[field];
      });
      const first = form.querySelector(".is-invalid");
      if (first) { first.focus(); }
    },

    renderPagination: function (container, info, onJump) {
      if (!container) { return; }
      const page = info.page || 1;
      const pages = info.pages || 1;
      const total = info.total || 0;
      if (!total) { container.innerHTML = ""; return; }
      let html = '<div class="d-flex justify-content-between align-items-center flex-wrap gap-2">';
      html += '<span class="text-muted small">共 ' + total + ' 条，第 ' + page + "/" + pages + " 页</span>";
      html += '<ul class="pagination pagination-sm mb-0">';
      html += '<li class="page-item ' + (page <= 1 ? "disabled" : "") + '"><a class="page-link" data-page="' + (page - 1) + '" href="#">上一页</a></li>';
      const start = Math.max(1, page - 2);
      const end = Math.min(pages, start + 4);
      for (let i = start; i <= end; i++) {
        html += '<li class="page-item ' + (i === page ? "active" : "") + '"><a class="page-link" data-page="' + i + '" href="#">' + i + "</a></li>";
      }
      html += '<li class="page-item ' + (page >= pages ? "disabled" : "") + '"><a class="page-link" data-page="' + (page + 1) + '" href="#">下一页</a></li>';
      html += "</ul></div>";
      container.innerHTML = html;
      container.querySelectorAll("a[data-page]").forEach(function (link) {
        link.addEventListener("click", function (event) {
          event.preventDefault();
          const target = parseInt(this.getAttribute("data-page"), 10);
          if (target >= 1 && target <= pages && target !== page) { onJump(target); }
        });
      });
    },

    statusBadge: function (status, text) {
      const map = { in: "badge-in", paid: "badge-paid", free: "badge-free", monthly: "badge-monthly", anomaly: "badge-anomaly", unpaid: "badge-anomaly" };
      return '<span class="badge rounded-pill ' + (map[status] || "badge-soft") + '">' + (text || status) + "</span>";
    },

    escape: function (text) {
      return String(text === undefined || text === null ? "" : text).replace(/[&<>"']/g, function (c) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
      });
    },

    plate: function (text) {
      return '<span class="plate">' + App.escape(text || "-") + "</span>";
    }
  };

  global.App = App;
})(window);