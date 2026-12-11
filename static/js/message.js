/* 消息中心：会话列表（管理员）、对话、发送、系统提醒推送 */
(function () {
  "use strict";

  const isAdmin = Boolean(document.querySelector("#threadList"));
  const state = { userId: "", threads: [] };
  const chatBody = document.getElementById("chatBody");
  const chatTitle = document.getElementById("chatTitle");

  function bubble(item) {
    const mine = !item.from_admin;
    const align = mine ? "text-end" : "text-start";
    const tone = item.from_admin ? "bg-white" : "bg-primary text-white";
    const label = item.from_admin
      ? (item.category === "system" ? "系统提醒" : "管理员") : "我";
    return '<div class="mb-2 ' + align + '">' +
      '<div class="small text-muted">' + App.escape(label) + " · " + item.created_at + "</div>" +
      '<div class="d-inline-block px-3 py-2 rounded ' + tone + '" style="max-width:78%;white-space:pre-wrap">' +
      App.escape(item.content) + "</div></div>";
  }

  async function loadThreads() {
    const list = document.getElementById("threadList");
    if (!list) { return; }
    const res = await App.get("/api/messages/threads/");
    if (!res.status) { list.innerHTML = '<div class="list-group-item text-danger small">' + App.escape(res.error) + "</div>"; return; }
    state.threads = res.data.results;
    list.innerHTML = state.threads.length ? state.threads.map(function (item) {
      const active = String(item.user_id) === String(state.userId) ? " active" : "";
      return '<a href="#" class="list-group-item list-group-item-action d-flex justify-content-between align-items-center' + active + '" data-user="' + item.user_id + '">' +
        '<span><b>' + App.escape(item.name) + "</b><br><span class=\"small text-muted\">" + item.last_at + "</span></span>" +
        (item.unread ? '<span class="badge bg-danger rounded-pill">' + item.unread + "</span>" : "") +
        "</a>";
    }).join("") : '<div class="list-group-item text-muted small">暂无会话</div>';

    list.querySelectorAll("[data-user]").forEach(function (link) {
      link.addEventListener("click", function (event) {
        event.preventDefault();
        state.userId = this.getAttribute("data-user");
        loadThreads();
        loadChat();
      });
    });

    const target = document.getElementById("pushTarget");
    if (target) {
      target.innerHTML = '<option value="">全部启用用户</option>' + state.threads.map(function (item) {
        return '<option value="' + item.user_id + '">' + App.escape(item.name) + "（" + App.escape(item.username) + "）</option>";
      }).join("");
    }
  }

  async function loadChat() {
    const res = await App.get("/api/messages/", state.userId ? { user_id: state.userId } : {});
    if (!res.status) { App.toast(res.error, "error"); return; }
    const data = res.data;
    chatTitle.textContent = isAdmin
      ? "与 " + (data.username || "") + " 的对话" : "我的消息";
    chatBody.innerHTML = data.results.length
      ? data.results.map(bubble).join("")
      : '<div class="text-muted small text-center py-4">还没有消息，先打个招呼吧</div>';
    chatBody.scrollTop = chatBody.scrollHeight;
  }

  document.getElementById("sendForm").addEventListener("submit", async function (event) {
    event.preventDefault();
    const input = document.getElementById("contentInput");
    const content = input.value.trim();
    if (!content) { return; }
    const data = new URLSearchParams({ content: content });
    if (isAdmin && state.userId) { data.append("user_id", state.userId); }
    const res = await App.postForm("/api/messages/send/", data);
    if (!res.status) { App.toast(res.error, "error"); return; }
    input.value = "";
    loadChat();
    if (isAdmin) { loadThreads(); }
  });

  document.getElementById("contentInput").addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      document.getElementById("sendForm").requestSubmit();
    }
  });

  const refresh = document.getElementById("refreshThreads");
  if (refresh) { refresh.addEventListener("click", loadThreads); }

  const pushBtn = document.getElementById("pushBtn");
  if (pushBtn) {
    const pushModal = bootstrap.Modal.getOrCreateInstance(document.getElementById("pushModal"));
    pushBtn.addEventListener("click", function () { pushModal.show(); });
    document.getElementById("pushForm").addEventListener("submit", async function (event) {
      event.preventDefault();
      const res = await App.postForm("/api/messages/push/", new FormData(this));
      if (!res.status) { App.toast(res.error, "error"); return; }
      pushModal.hide();
      App.toast(res.data.message);
      this.reset();
    });
  }

  loadThreads();
  loadChat();
})();