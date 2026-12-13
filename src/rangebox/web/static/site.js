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

const form = document.querySelector("#upload");
form?.addEventListener("submit", (event) => {
  event.preventDefault();
  const picker = form.querySelector("input");
  const file = picker.files[0];
  if (!file || picker.disabled) return;

  const status = form.querySelector("#upload-status");
  const progress = form.querySelector("progress");
  const submit = form.querySelector("button");
  picker.disabled = submit.disabled = true;
  progress.hidden = false;
  progress.value = 0;
  status.textContent = "Отправляем файл…";
  const request = new XMLHttpRequest();
  request.open("PUT", "/api/files?" + new URLSearchParams({ name: file.name }));
  request.responseType = "json";
  request.upload.onprogress = ({ loaded, total }) => {
    if (!total) return;
    progress.value = Math.floor(100 * loaded / total);
    status.textContent = progress.value === 100 ? "Сохраняем файл…" : "Загружено " + progress.value + "%";
  };
  request.onloadend = () => {
    if (request.status === 201) {
      const destination = new URL(location.href);
      destination.hash = request.response.id;
      destination.searchParams.set("uploaded", request.response.id);
      location.replace(destination);
      return;
    }
    status.textContent = request.response?.detail || "Загрузка прервана. Повторите попытку.";
    progress.hidden = true;
    picker.disabled = submit.disabled = false;
  };
  request.send(file);
});

const uploaded = new URLSearchParams(location.search).get("uploaded");
if (form && uploaded && document.getElementById(uploaded)?.matches(".file")) {
  form.querySelector("#upload-status").textContent = "Файл добавлен в каталог";
  history.replaceState(null, "", location.pathname + location.hash);
}

files?.querySelectorAll(".copy").forEach((button) => {
  button.hidden = false;
  button.addEventListener("click", async () => {
    const row = button.closest(".file");
    const result = row.querySelector(".result");
    const path = row.querySelector(".download").pathname;
    const url = new URL(path, files.dataset.base || location.origin).href;
    try {
      await navigator.clipboard.writeText(url);
      result.dataset.state = "partial";
      result.textContent = "Ссылка скопирована";
    } catch {
      const field = document.createElement("input");
      field.className = "share-url";
      field.readOnly = true;
      field.value = url;
      field.setAttribute("aria-label", "Ссылка для скачивания");
      result.replaceChildren(field);
      field.select();
    }
  });
});
