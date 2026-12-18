const connBadge = document.getElementById("connBadge");
const btnYt = document.getElementById("btnYt");
const btnDy = document.getElementById("btnDy");
const chkAuto = document.getElementById("chkAuto");
const logBox = document.getElementById("logBox");

function renderStatus(st) {
  if (!st) return;
  connBadge.textContent = st.connected ? "本地服务已连接" : "未检测到回响";
  connBadge.className = st.connected ? "badge ok" : "badge";
  chkAuto.checked = st.autoSync !== false;
  if (st.lastSync) {
    const parts = [];
    if (st.lastSync.youtube) parts.push(`油管：${st.lastSync.youtube}`);
    if (st.lastSync.douyin) parts.push(`抖音：${st.lastSync.douyin}`);
    if (st.lastSync.updatedAt) parts.push(`时间：${st.lastSync.updatedAt}`);
    if (parts.length) logBox.textContent = parts.join("\n");
  }
}

chrome.runtime.sendMessage({ type: "GET_STATUS" }, renderStatus);

async function trigger(type, btn) {
  btn.disabled = true;
  logBox.textContent = "正在同步，请稍候...";
  chrome.runtime.sendMessage({ type }, (res) => {
    btn.disabled = false;
    logBox.textContent = (res && res.message) || "操作完成";
    chrome.runtime.sendMessage({ type: "GET_STATUS" }, renderStatus);
  });
}

btnYt.addEventListener("click", () => trigger("SYNC_YOUTUBE", btnYt));
btnDy.addEventListener("click", () => trigger("SYNC_DOUYIN", btnDy));
chkAuto.addEventListener("change", () => {
  chrome.runtime.sendMessage({ type: "SET_AUTO_SYNC", enabled: chkAuto.checked });
});
