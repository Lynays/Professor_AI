这是按讲义「从左到右比较相邻项，大的移到右边」做的 [4,2,5] 升序冒泡动画。首帧停在**第一次交换之前**（高亮位置 1 和 2 的 4 与 2），位置一律从 1 开始数，每帧都会上报当前数组、比较位置与步骤。

```interactive-visual
<!-- title: 冒泡排序·[4,2,5] 升序 | canvas: dark -->
<style>
  .bub-box { fill: var(--viz-surface); stroke: var(--viz-line); stroke-width: 1.5; }
  .bub-cmp { stroke: var(--viz-accent); stroke-width: 4; }
  .bub-sorted { fill: var(--viz-accent-soft); }
  .bub-val { fill: var(--viz-ink); font-size: 30px; font-weight: 700; }
  .bub-idx { fill: var(--viz-muted); font-size: 13px; }
  .bub-arrow { stroke: var(--viz-accent); stroke-width: 2.5; }
  .bub-head { fill: var(--viz-accent); }
  .bub-tag { fill: var(--viz-accent); font-size: 13px; font-weight: 600; }
</style>

<div class="viz-root">
  <svg id="stage" class="viz-stage" viewBox="0 0 520 240" role="img" aria-label="冒泡排序逐步演示">
    <g id="boxes"></g>
    <g id="marks"></g>
  </svg>

  <div class="viz-metrics">
    <div class="viz-metric"><span class="viz-metric-label">当前数组</span><span class="viz-metric-value" id="mArray">—</span></div>
    <div class="viz-metric"><span class="viz-metric-label">比较位置</span><span class="viz-metric-value" id="mPos">—</span></div>
    <div class="viz-metric"><span class="viz-metric-label">步骤</span><span class="viz-metric-value" id="mStep">—</span></div>
  </div>

  <div class="viz-actions">
    <button class="viz-btn" id="btnPrev">上一步</button>
    <button class="viz-btn" id="btnNext">下一步</button>
    <button class="viz-btn" id="btnReset">重置</button>
  </div>

  <div class="viz-caption" id="caption"></div>
</div>

<script>
(function () {
  var XS = [45, 215, 385];   // 三个方框的左上角 x
  var W = 90, H = 96, Y = 62; // 方框尺寸与位置

  var frames = [
    { array: [4, 2, 5], positions: [1, 2], pair: [4, 2], swapped: false, sortedFrom: null, step: 1,
      label: "交换前：比较位置 1 和位置 2 的 4 与 2，4 > 2，需要交换。" },
    { array: [2, 4, 5], positions: [1, 2], pair: [4, 2], swapped: true, sortedFrom: null, step: 2,
      label: "交换后：数组变为 [2, 4, 5]，比较位置右移一位。" },
    { array: [2, 4, 5], positions: [2, 3], pair: [4, 5], swapped: false, sortedFrom: null, step: 3,
      label: "比较位置 2 和位置 3 的 4 与 5，4 < 5，不交换。" },
    { array: [2, 4, 5], positions: [], pair: [], swapped: false, sortedFrom: 3, step: 4,
      label: "第 1 轮结束：最大值 5 已归位到位置 3，本轮未再发生交换。" },
    { array: [2, 4, 5], positions: [1, 2], pair: [2, 4], swapped: false, sortedFrom: 3, step: 5,
      label: "第 2 轮：比较位置 1 和位置 2 的 2 与 4，2 < 4，不交换。" },
    { array: [2, 4, 5], positions: [], pair: [], swapped: false, sortedFrom: 1, step: 6,
      label: "排序完成：[2, 4, 5]。整轮没有发生交换，说明已经有序。" }
  ];

  var elBoxes = document.getElementById("boxes");
  var elMarks = document.getElementById("marks");
  var elArray = document.getElementById("mArray");
  var elPos = document.getElementById("mPos");
  var elStep = document.getElementById("mStep");
  var elCap = document.getElementById("caption");
  var btnPrev = document.getElementById("btnPrev");
  var btnNext = document.getElementById("btnNext");
  var btnReset = document.getElementById("btnReset");

  var cur = 0;

  function drawBoxes(f) {
    var html = "";
    for (var i = 0; i < 3; i++) {
      var x = XS[i];
      var isCmp = f.positions.indexOf(i + 1) >= 0;
      var isSorted = f.sortedFrom !== null && (i + 1) >= f.sortedFrom;
      var cls = "bub-box" + (isCmp ? " bub-cmp" : "") + (isSorted ? " bub-sorted" : "");
      html += '<rect class="' + cls + '" x="' + x + '" y="' + Y + '" width="' + W + '" height="' + H + '" rx="12"/>';
      html += '<text class="bub-val" x="' + (x + W / 2) + '" y="' + (Y + H / 2 + 11) + '" text-anchor="middle">' + f.array[i] + '</text>';
      html += '<text class="bub-idx" x="' + (x + W / 2) + '" y="' + (Y + H + 22) + '" text-anchor="middle">位置 ' + (i + 1) + '</text>';
      if (isSorted) {
        html += '<text class="bub-tag" x="' + (x + W / 2) + '" y="' + (Y + H + 42) + '" text-anchor="middle">✓ 已归位</text>';
      }
    }
    elBoxes.innerHTML = html;
  }

  function drawMarks(f) {
    var html = "";
    if (f.positions.length === 2) {
      var x1 = XS[f.positions[0] - 1] + W + 6;
      var x2 = XS[f.positions[1] - 1] - 6;
      var y = 46;
      html += '<line class="bub-arrow" x1="' + x1 + '" y1="' + y + '" x2="' + x2 + '" y2="' + y + '"/>';
      html += '<polygon class="bub-head" points="' + x1 + ',' + y + ' ' + (x1 + 10) + ',' + (y - 5.5) + ' ' + (x1 + 10) + ',' + (y + 5.5) + '"/>';
      html += '<polygon class="bub-head" points="' + x2 + ',' + y + ' ' + (x2 - 10) + ',' + (y - 5.5) + ' ' + (x2 - 10) + ',' + (y + 5.5) + '"/>';
      html += '<text class="bub-tag" x="' + ((x1 + x2) / 2) + '" y="' + (y - 10) + '" text-anchor="middle">' + (f.swapped ? "交换" : "比较") + '</text>';
    }
    elMarks.innerHTML = html;
  }

  function render(idx) {
    cur = Math.max(0, Math.min(frames.length - 1, idx));
    var f = frames[cur];

    drawBoxes(f);
    drawMarks(f);

    elArray.textContent = "[" + f.array.join(", ") + "]";
    elPos.textContent = f.positions.length ? (f.positions[0] + " 与 " + f.positions[1]) : "—";
    elStep.textContent = f.step + " / " + frames.length;
    elCap.textContent = f.label;

    btnPrev.disabled = (cur === 0);
    btnNext.disabled = (cur === frames.length - 1);

    window.ProfessorViz.reportState({
      summary: "第 " + f.step + " 步：" + f.label,
      params: {
        array: f.array,
        positions: f.positions,
        order: "ascending",
        compared: f.pair.length ? (f.pair[0] + " 与 " + f.pair[1]) : "无",
        swapped: f.swapped
      },
      metrics: { step: f.step, index: cur }
    });
  }

  btnPrev.addEventListener("click", function () { render(cur - 1); });
  btnNext.addEventListener("click", function () { render(cur + 1); });
  btnReset.addEventListener("click", function () { render(0); });

  render(0);
})();
</script>
```

怎么读这帧动画：

- **首帧**就是「首次交换之前」：数组 [4, 2, 5]，高亮的是位置 1 和 2，二者之间的双向箭头表示「正在比较这两项」，所以读数栏里比较位置显示「1 与 2」。
- 点「下一步」会看到 4 和 2 交换，数组变成 [2, 4, 5]（这一步是「大的移到右边」的结果）；继续点就是比较位置 2 和 3，判断 4 与 5 要不要交换。
- 第 1 轮结束时长出「✓ 已归位」，说明最大值 5 已经落到位置 3；第 2 轮再比较一次位置 1 和 2 仍不交换，说明整个数组已有序，排序结束。
- 「重置」回到第一帧，方便你从头再走一遍；每一步的数组、比较位置和步骤号都会同步上报。