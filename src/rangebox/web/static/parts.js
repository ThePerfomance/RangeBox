const pageSize = 32;
const maxPartSize = 4 * 1024 * 1024;
const formatNumber = new Intl.NumberFormat("ru-RU").format;

function setupTransfer(panel) {
  const row = panel.closest(".file");
  const url = row.querySelector(".download").href;
  const size = Number(panel.dataset.size);
  const partSize = Math.min(maxPartSize, Math.ceil(size / pageSize));
  const total = Math.ceil(size / partSize);
  const button = panel.querySelector(".transfer");
  const reset = panel.querySelector(".reset-parts");
  const save = panel.querySelector(".save-parts");
  const slow = panel.querySelector(".slow");
  const message = panel.querySelector(".part-message");
  const pieces = panel.querySelector(".pieces");
  const pages = panel.querySelector(".part-pages");
  const previous = pages.querySelector(".previous");
  const next = pages.querySelector(".next");
  const chunks = [];
  let etag = null;
  let controller = null;
  let page = 0;
  let follow = true;

  function range(index) {
    return [index * partSize, Math.min(size, (index + 1) * partSize) - 1];
  }

  function render() {
    const completed = chunks.length;
    const bytes = Math.min(completed * partSize, size);
    const finished = completed === total;
    const running = Boolean(controller);
    if (follow) page = Math.floor(Math.min(completed, total - 1) / pageSize);
    const first = page * pageSize;
    const end = Math.min(first + pageSize, total);
    pieces.style.setProperty("--columns", Math.min(total, pageSize));
    const cells = document.createDocumentFragment();
    for (let i = first; i < end; i++) {
      const cell = document.createElement("span");
      const [start, last] = range(i);
      cell.className = "piece";
      if (i < completed) cell.classList.add("done");
      if (i === completed && running) cell.classList.add("active");
      if (i === completed && !running && completed) cell.classList.add("resume");
      cell.title = `№ ${i + 1} · байты ${formatNumber(start)}–${formatNumber(last)}`;
      cells.append(cell);
    }
    pieces.replaceChildren(cells);
    pages.hidden = total <= pageSize;
    pages.querySelector("span").textContent = `${first + 1}–${end}`;
    previous.disabled = first === 0;
    next.disabled = end === total;
    panel.querySelector(".percent").textContent = Math.floor(bytes / size * 100) + "%";
    panel.querySelector(".received").textContent = `${formatNumber(bytes)} из ${formatNumber(size)} байт`;
    panel.querySelector(".part-count").textContent = `Фрагменты: ${completed} из ${total}`;
    const [start, last] = range(Math.min(completed, total - 1));
    const label = finished ? "Последний фрагмент" : running ? "Запрос" : "Следующий запрос";
    panel.querySelector(".byte-range").textContent = `${label} · Range: bytes=${start}-${last}`;
    button.hidden = finished && save.hasAttribute("href");
    button.textContent = running ? "Пауза" : completed ? "Продолжить" : "Начать скачивание";
    reset.hidden = running || (!completed && !etag);
    save.hidden = !save.hasAttribute("href");
    slow.parentElement.hidden = finished;
  }

  async function download(signal) {
    message.textContent = "Идёт скачивание";
    while (chunks.length < total) {
      const [start, last] = range(chunks.length);
      const headers = { Range: `bytes=${start}-${last}` };
      if (etag) headers["If-Range"] = etag;
      const response = await fetch(url, { headers, signal, cache: "no-store" });
      const version = response.headers.get("ETag");
      if (response.status !== 206 || !version || (etag && etag !== version) ||
          response.headers.get("Content-Range") !== `bytes ${start}-${last}/${size}`) {
        await response.body?.cancel();
        if (response.status === 200 || response.status === 416 || response.status === 206) {
          throw new Error("Файл или диапазон изменился. Обновите каталог и начните заново.");
        }
        throw new Error(`HTTP ${response.status}. Повторите запрос.`);
      }
      const chunk = await response.blob();
      signal.throwIfAborted();
      if (chunk.size !== last - start + 1) throw new Error("Фрагмент получен не полностью.");
      etag = version;
      chunks.push(chunk);
      if (chunks.length < total) {
        render();
        if (slow.checked) await new Promise(resolve => setTimeout(resolve, 200));
        signal.throwIfAborted();
      }
    }
    save.href = URL.createObjectURL(new Blob(chunks, { type: "application/octet-stream" }));
    message.textContent = "Все фрагменты получены. Сохраните файл на устройство.";
  }

  button.addEventListener("click", async () => {
    if (controller) {
      controller.abort();
      controller = null;
      message.textContent = "Пауза. Для докачки оставьте вкладку открытой.";
      render();
      return;
    }
    follow = true;
    controller = new AbortController();
    const { signal } = controller;
    render();
    try {
      await download(signal);
    } catch (error) {
      if (signal.aborted) return;
      message.textContent = error instanceof TypeError
        ? "Связь прервалась. Проверьте сеть и возобновите скачивание."
        : error.message;
    } finally {
      if (!signal.aborted) {
        controller = null;
        render();
      }
    }
  });

  previous.onclick = () => { follow = false; page--; render(); };
  next.onclick = () => { follow = false; page++; render(); };
  reset.onclick = () => {
    if (save.hasAttribute("href")) URL.revokeObjectURL(save.href);
    save.removeAttribute("href");
    chunks.length = 0;
    etag = null;
    follow = true;
    message.textContent = "";
    render();
    button.focus();
  };
  panel.addEventListener("toggle", render, { once: true });
}

document.querySelectorAll(".parts").forEach(panel => {
  panel.hidden = false;
  setupTransfer(panel);
});
