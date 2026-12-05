/* 营业时间：0 = 周日 … 6 = 周六。格式 [开门, 关门]，24 小时制。
   改这里就能改营业状态，不用动页面上的文字。
   每天都营业；以后要设休息日，把那天改成 null，并在下面补一句判断即可。 */
var HOURS = {
  0: ["9:00", "20:00"],
  1: ["8:30", "21:00"],
  2: ["8:30", "21:00"],
  3: ["8:30", "21:00"],
  4: ["8:30", "21:00"],
  5: ["8:30", "21:00"],
  6: ["8:30", "21:00"]
};

(function () {
  "use strict";

  var el = document.getElementById("status");
  if (!el) return;

  function toMin(t) {
    var p = t.split(":");
    return Number(p[0]) * 60 + Number(p[1]);
  }

  var now = new Date();
  var day = now.getDay();
  var cur = now.getHours() * 60 + now.getMinutes();
  var today = HOURS[day];
  if (!today) return;

  var openAt = toMin(today[0]);
  var closeAt = toMin(today[1]);

  if (cur >= openAt && cur < closeAt) {
    el.textContent = "现在营业 · " + today[1] + " 关门";
    el.setAttribute("data-open", "true");
  } else if (cur < openAt) {
    el.textContent = "还没开门 · " + today[0] + " 开始";
    el.setAttribute("data-open", "false");
  } else {
    var next = HOURS[(day + 1) % 7];
    var label = next ? "明天 " + next[0] + " 开门" : "明天休息";
    el.textContent = "今天打烊了 · " + label;
    el.setAttribute("data-open", "false");
  }
})();
