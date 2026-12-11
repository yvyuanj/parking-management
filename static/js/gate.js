/* 车辆入场 / 出场：浏览器摄像头抓拍 + Ajax 识别 + 业务提交 */
(function () {
  "use strict";

  const mode = window.GATE_MODE || "entry";
  const video = document.getElementById("video");
  const shot = document.getElementById("shot");
  const placeholder = document.getElementById("cameraPlaceholder");
  const cameraState = document.getElementById("cameraState");
  const openCameraBtn = document.getElementById("openCameraBtn");
  const captureBtn = document.getElementById("captureBtn");
  const retakeBtn = document.getElementById("retakeBtn");
  const fileInput = document.getElementById("fileInput");
  const plateInput = document.getElementById("plateInput");
  const plateText = document.getElementById("plateText");
  const confidenceBar = document.getElementById("confidenceBar");
  const confidenceText = document.getElementById("confidenceText");
  const elapsedText = document.getElementById("elapsedText");
  const submitBtn = document.getElementById("submitBtn");
  const lowTip = document.getElementById("lowConfidenceTip");
  const entryTimeBox = document.getElementById("entryTimeBox");
  const entryTimeInput = document.getElementById("entryTimeInput");
  const resultBox = document.getElementById("resultBox");

  let stream = null;
  let currentImage = "";
  let lastConfidence = null;
  let recognizedPlate = "";
  let manualOverride = false;

  const threshold = window.MIN_CONFIDENCE || 0.7;

  function setCameraState(text, tone) {
    cameraState.textContent = text;
    cameraState.className = "badge " + (tone || "badge-soft");
  }

  async function openCamera() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: "environment" },
        audio: false
      });
      video.srcObject = stream;
      video.classList.remove("d-none");
      shot.classList.add("d-none");
      placeholder.classList.add("d-none");
      captureBtn.disabled = false;
      retakeBtn.disabled = true;
      setCameraState("摄像头已开启", "badge-in");
    } catch (err) {
      setCameraState("摄像头不可用", "badge-anomaly");
      App.toast("无法打开摄像头：请确认使用 127.0.0.1 访问并已授权。可直接上传照片识别。", "error");
      placeholder.classList.remove("d-none");
      placeholder.innerHTML = '<div class="mb-2" style="font-size:2rem;">🚫</div>摄像头不可用<br><span class="small">请检查浏览器权限，或改用「上传图片识别」</span>';
    }
  }

  function captureFrame() {
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth || 1280;
    canvas.height = video.videoHeight || 720;
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.86);
  }

  async function recognize(imageData) {
    currentImage = imageData;
    elapsedText.textContent = "识别中…";
    try {
      const res = await App.post("/api/gate/recognize/", { image: imageData });
      if (!res.status) {
        App.toast(res.error || "识别失败", "error");
        elapsedText.textContent = "";
        return;
      }
      const data = res.data;
      elapsedText.textContent = "识别耗时 " + data.elapsed_ms + " ms · 引擎 " + (data.engine || "-");
      confidenceBar.style.width = Math.round((data.confidence || 0) * 100) + "%";
      confidenceBar.className = "progress-bar " + ((data.confidence || 0) >= threshold ? "bg-success" : "bg-warning");
      confidenceText.textContent = (data.confidence || 0).toFixed(2);
      lastConfidence = data.confidence || 0;

      if (data.plate_no) {
        plateInput.value = data.plate_no;
        plateText.textContent = data.plate_no;
        recognizedPlate = data.plate_no;
        manualOverride = false;
      } else {
        plateText.textContent = "未识别";
        App.toast(data.message || "未识别到车牌，请手动输入", "warn");
      }
      lowTip.classList.toggle("d-none", !(data.low_confidence || !data.plate_no));
      submitBtn.disabled = false;
      if (data.message) { App.toast(data.message, data.plate_no ? "warn" : "error"); }
    } catch (err) {
      App.toast("识别请求失败：" + err.message, "error");
      elapsedText.textContent = "";
    }
  }

  openCameraBtn.addEventListener("click", openCamera);

  captureBtn.addEventListener("click", function () {
    if (!stream) { App.toast("请先开启摄像头", "warn"); return; }
    const data = captureFrame();
    shot.src = data;
    shot.classList.remove("d-none");
    video.classList.add("d-none");
    retakeBtn.disabled = false;
    captureBtn.disabled = true;
    recognize(data);
  });

  retakeBtn.addEventListener("click", function () {
    shot.classList.add("d-none");
    video.classList.remove("d-none");
    captureBtn.disabled = false;
    retakeBtn.disabled = true;
    resultBox.classList.add("d-none");
  });

  fileInput.addEventListener("change", function () {
    const file = this.files && this.files[0];
    if (!file) { return; }
    const reader = new FileReader();
    reader.onload = function (event) {
      shot.src = event.target.result;
      shot.classList.remove("d-none");
      video.classList.add("d-none");
      placeholder.classList.add("d-none");
      if (stream) { captureBtn.disabled = true; }
      retakeBtn.disabled = false;
      submitBtn.disabled = false;
      recognize(event.target.result);
    };
    reader.readAsDataURL(file);
  });

  plateInput.addEventListener("input", function () {
    const value = this.value.toUpperCase().trim();
    this.value = value;
    plateText.textContent = value || "— — —";
    manualOverride = value !== recognizedPlate;
    this.classList.remove("is-invalid");
  });

  submitBtn.addEventListener("click", async function () {
    const plate = plateInput.value.trim().toUpperCase();
    if (!plate) {
      plateInput.classList.add("is-invalid");
      document.getElementById("plateError").textContent = "请填写车牌号";
      return;
    }
    submitBtn.disabled = true;
    submitBtn.textContent = "处理中…";
    const payload = {
      plate: plate,
      image: currentImage,
      confidence: lastConfidence,
      manual: manualOverride || !currentImage
    };
    if (mode === "exit" && !entryTimeBox.classList.contains("d-none") && entryTimeInput.value) {
      payload.entry_time = entryTimeInput.value;
    }
    const unpaidBox = document.getElementById("unpaidBox");
    if (mode === "exit" && unpaidBox && unpaidBox.checked) {
      payload.unpaid = 1;
    }
    try {
      const url = mode === "entry" ? "/api/gate/entry/" : "/api/gate/exit/";
      const res = await App.post(url, payload);
      if (!res.status) {
        if (res.code === "NO_ENTRY") {
          entryTimeBox.classList.remove("d-none");
          entryTimeInput.value = res.data && res.data.server_time
            ? res.data.server_time : window.SERVER_NOW;
          App.toast(res.error, "warn");
        } else {
          App.toast(res.error || "处理失败", "error");
        }
        return;
      }
      showResult(res.data);
      App.toast(res.data.message || "处理成功");
      loadRecent();
      entryTimeBox.classList.add("d-none");
      resetAfterSuccess();
    } catch (err) {
      App.toast("提交失败：" + err.message, "error");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = mode === "entry" ? "确认进场" : "确认出场并结算";
    }
  });

  /* 处理成功清空当前抓拍，避免同一张图被再次提交 */
  function resetAfterSuccess() {
    currentImage = "";
    lastConfidence = null;
    recognizedPlate = "";
    manualOverride = false;
    plateInput.value = "";
    plateText.textContent = "— — —";
    shot.classList.add("d-none");
    shot.removeAttribute("src");
    video.classList.remove("d-none");
    placeholder.classList.remove("d-none");
    confidenceBar.style.width = "0%";
    confidenceBar.className = "progress-bar";
    confidenceText.textContent = "0.00";
    elapsedText.textContent = "";
    lowTip.classList.add("d-none");
    submitBtn.disabled = true;
    captureBtn.disabled = false;
    retakeBtn.disabled = true;
  }

  function showResult(data) {
    resultBox.classList.remove("d-none");
    document.getElementById("resultTitle").textContent = data.message || "处理成功";
    if (mode === "entry") {
      document.getElementById("resultAmount").textContent =
        "进场时间 " + data.entry_time + (data.space ? " · 车位 " + data.space : "");
      document.getElementById("billingDetail").textContent = "";
    } else {
      document.getElementById("resultAmount").innerHTML =
        (data.amount || "0.00") + " <small>元</small>";
      document.getElementById("resultDuration").textContent =
        "停车时长 " + (data.duration_text || "-") + " · " + (data.status_display || "");
      document.getElementById("billingDetail").textContent = data.billing_detail || "";
    }
  }

  async function loadRecent() {
    const body = document.getElementById("recentBody");
    try {
      const res = await App.get("/api/records/", {});
      if (!res.status) { return; }
      const rows = (res.data.results || []).slice(0, 5);
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="5" class="text-center text-muted py-3">暂无记录</td></tr>';
        return;
      }
      body.innerHTML = rows.map(function (row) {
        return "<tr><td>" + App.plate(row.plate_no) + "</td><td class='small'>" +
          (row.entry_time || "-") + "</td><td class='small'>" + (row.exit_time || "-") +
          "</td><td>" + row.amount + "</td><td>" +
          App.statusBadge(row.status, row.status_display) + "</td></tr>";
      }).join("");
    } catch (err) {
      body.innerHTML = '<tr><td colspan="5" class="text-center text-muted py-3">加载失败</td></tr>';
    }
  }

  loadRecent();
})();