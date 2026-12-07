document.querySelectorAll("button[data-url]").forEach((button) => {
  button.addEventListener("click", async () => {
    const output = button.closest("li").querySelector(".result");
    button.disabled = true;
    output.textContent = "Проверяем HTTP Range…";
    try {
      const response = await fetch(button.dataset.url, {
        headers: { Range: "bytes=0-1023" },
      });
      const range = response.headers.get("Content-Range");
      if (response.status === 206) {
        const bytes = await response.arrayBuffer();
        output.textContent = `HTTP 206 · ${range} · получено ${bytes.byteLength} байт`;
      } else {
        await response.body?.cancel();
        output.textContent = `HTTP ${response.status}${range ? ` · ${range}` : ""}`;
      }
    } catch {
      output.textContent = "Не удалось выполнить запрос. Попробуйте ещё раз.";
    } finally {
      button.disabled = false;
    }
  });
});
