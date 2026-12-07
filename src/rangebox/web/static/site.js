const files = document.querySelector(".files");

files?.querySelectorAll(".probe").forEach((button) => {
  button.addEventListener("click", async () => {
    if (button.getAttribute("aria-disabled") === "true") return;

    const output = button.closest(".file").querySelector(".result");
    button.setAttribute("aria-disabled", "true");
    output.dataset.state = "pending";
    output.textContent = "Проверяем HTTP Range…";

    try {
      const response = await fetch(button.dataset.url, {
        headers: { Range: files.dataset.range },
      });
      const range = response.headers.get("Content-Range");
      if (response.status === 206 && range) {
        const bytes = await response.arrayBuffer();
        output.dataset.state = "partial";
        output.textContent = `HTTP 206 · ${range} · получено ${bytes.byteLength} байт`;
        return;
      }

      await response.body?.cancel();
      output.dataset.state = response.ok ? "complete" : "error";
      if (response.status === 200) {
        output.textContent = "HTTP 200 · сервер отправил полный файл";
      } else {
        output.textContent = `HTTP ${response.status}${range ? ` · ${range}` : ""}`;
      }
    } catch {
      output.dataset.state = "error";
      output.textContent = "Не удалось выполнить запрос. Попробуйте ещё раз.";
    } finally {
      button.removeAttribute("aria-disabled");
    }
  });
  button.hidden = false;
});
