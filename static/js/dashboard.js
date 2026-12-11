/* 数据看板：指标卡 + 三张 ECharts 图表 + 当日流水弹窗 */
(function () {
  "use strict";

  const charts = {};

  function initChart(id) {
    const el = document.getElementById(id);
    if (!el) { return null; }
    if (!charts[id]) { charts[id] = echarts.init(el); }
    return charts[id];
  }

  function setText(id, value) {
    const el = document.getElementById(id);
    if (el) { el.firstChild.nodeValue = value; }
  }

  function renderOverview(data) {
    setText("statEntry", data.today_entry);
    setText("statExit", data.today_exit);
    const occupied = document.getElementById("statOccupied");
    occupied.firstChild.nodeValue = data.occupied;
    occupied.querySelector(".stat-unit").textContent = "/ " + data.total_spaces;
    setText("statRate", data.occupancy_rate);
    setText("statIncome", data.today_income.toFixed(2));
    setText("statAnomaly", data.pending_anomaly);
  }

  function renderIncome(trend) {
    const chart = initChart("incomeChart");
    if (!chart) { return; }
    chart.setOption({
      tooltip: {
        trigger: "axis",
        formatter: function (params) {
          const item = params[0];
          return item.axisValue + "<br/>收入：" + item.data.toFixed(2) + " 元";
        }
      },
      grid: { left: 48, right: 24, top: 24, bottom: 36 },
      xAxis: { type: "category", data: trend.dates, boundaryGap: false },
      yAxis: { type: "value", name: "元", splitLine: { lineStyle: { color: "#eef2f7" } } },
      series: [{
        type: "line",
        smooth: true,
        symbolSize: 8,
        data: trend.income,
        itemStyle: { color: "#1b6ca8" },
        lineStyle: { width: 3 },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: "rgba(27,108,168,0.35)" },
            { offset: 1, color: "rgba(27,108,168,0.02)" }
          ])
        }
      }]
    }, true);

    chart.off("click");
    chart.on("click", function (params) {
      const year = new Date().getFullYear();
      const date = year + "-" + params.name;
      openDayModal(date);
    });
  }

  function renderTypes(items) {
    const chart = initChart("typeChart");
    if (!chart) { return; }
    chart.setOption({
      tooltip: { trigger: "item", formatter: "{b}: {c} 次 ({d}%)" },
      legend: { bottom: 0, icon: "circle" },
      series: [{
        type: "pie",
        radius: ["42%", "68%"],
        center: ["50%", "45%"],
        avoidLabelOverlap: true,
        itemStyle: { borderRadius: 6, borderColor: "#fff", borderWidth: 2 },
        label: { formatter: "{b}\n{d}%" },
        data: items
      }]
    }, true);
  }

  function renderHours(dist) {
    const chart = initChart("hourChart");
    if (!chart) { return; }
    chart.setOption({
      tooltip: { trigger: "axis" },
      grid: { left: 48, right: 24, top: 24, bottom: 40 },
      xAxis: { type: "category", data: dist.hours, axisLabel: { interval: 1, rotate: 0 } },
      yAxis: { type: "value", minInterval: 1, splitLine: { lineStyle: { color: "#eef2f7" } } },
      series: [{
        type: "bar",
        data: dist.counts,
        barWidth: "55%",
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: "#4f9dd4" },
            { offset: 1, color: "#1b6ca8" }
          ])
        }
      }]
    }, true);
  }

  async function openDayModal(date) {
    const modalEl = document.getElementById("dayModal");
    const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
    document.getElementById("dayModalDate").textContent = date;
    document.getElementById("dayModalBody").innerHTML = '<tr><td colspan="7" class="text-center text-muted">加载中…</td></tr>';
    document.getElementById("dayModalTotal").textContent = "0.00";
    modal.show();
    try {
      const res = await App.get("/api/stats/day/", { date: date });
      if (!res.status) { App.toast(res.error, "error"); return; }
      const data = res.data;
      document.getElementById("dayModalTotal").textContent = data.total.toFixed(2);
      if (!data.results.length) {
        document.getElementById("dayModalBody").innerHTML = '<tr><td colspan="7" class="text-center text-muted">当日暂无出场流水</td></tr>';
        return;
      }
      document.getElementById("dayModalBody").innerHTML = data.results.map(function (row) {
        return "<tr><td>" + App.plate(row.plate_no) + "</td><td>" + App.escape(row.owner_name) +
          "</td><td>" + row.entry_time + "</td><td>" + row.exit_time + "</td><td>" +
          row.duration_text + "</td><td class='text-danger'>" + row.amount + "</td><td>" +
          App.statusBadge("", row.status_display) + "</td></tr>";
      }).join("");
    } catch (err) {
      App.toast("加载流水失败", "error");
    }
  }

  async function loadStats() {
    try {
      const res = await App.get("/api/stats/");
      if (!res.status) { App.toast(res.error || "统计加载失败", "error"); return; }
      renderOverview(res.data.overview);
      renderIncome(res.data.income_trend);
      renderTypes(res.data.vehicle_type);
      renderHours(res.data.hour_distribution);
    } catch (err) {
      App.toast("统计数据加载失败：" + err.message, "error");
    }
  }

  window.addEventListener("resize", function () {
    Object.keys(charts).forEach(function (key) { charts[key].resize(); });
  });

  document.getElementById("refreshBtn").addEventListener("click", function () {
    loadStats();
    App.toast("已刷新");
  });

  loadStats();
  setInterval(loadStats, 60000);
})();