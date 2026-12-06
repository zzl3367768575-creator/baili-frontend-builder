/* photo-page · 第 25 轮
   唯一的动态内容：按当前时刻，把「第几炉」写准。
   四点三十起火、六点十分出炉，所以：
   六点之前是第一炉，十二点之前是第二炉，之后售罄。
   不是装饰，是真的在算。 */

(function () {
  "use strict";

  var slot = document.querySelector("[data-batch-slot]");
  if (!slot) return;

  var hour = new Date().getHours();
  var label = hour < 6 ? "第一炉" : hour < 12 ? "第二炉" : "今日售罄";

  slot.textContent = label;

  var mark = slot.closest(".hero__mark");
  if (mark && label === "今日售罄") {
    mark.style.color = "rgba(46, 35, 24, 0.5)";
  }
})();
