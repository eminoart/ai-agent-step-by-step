{
  // 복사 단추. 결과 칸에는 없다
  for (const b of document.querySelectorAll(".bar button")) {
    b.onclick = async () => {
      const pre = b.closest(".bar").nextElementSibling;
      try {
        await navigator.clipboard.writeText(pre.textContent);
        b.textContent = "복사됨";
      } catch {
        getSelection().selectAllChildren(pre);
        b.textContent = "선택됨";
      }
      setTimeout(() => (b.textContent = "복사"), 1500);
    };
  }
  // 어디까지 했는지는 이 브라우저에만 남긴다
  let done = {};
  try { done = JSON.parse(localStorage.getItem("ai-agent-steps") || "{}"); } catch {}
  for (const c of document.querySelectorAll("input[type=checkbox]")) {
    const link = document.querySelector(`.toc a[href="#${c.closest("section").id}"]`);
    const mark = () => link?.classList.toggle("done", c.checked);
    c.checked = !!done[c.id];
    mark();
    c.onchange = () => {
      done[c.id] = c.checked;
      try { localStorage.setItem("ai-agent-steps", JSON.stringify(done)); } catch {}
      mark();
    };
  }
}
