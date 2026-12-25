const form = document.querySelector("#render-form");
const button = document.querySelector("#generate");
const stage = document.querySelector("#stage-content");
const results = document.querySelector("#result-area");
const imageInput = document.querySelector("#image");
let previewUrl;

document.querySelector("#sample-shot").addEventListener("click", () => {
  form.reset();
  imageInput.dispatchEvent(new Event("change"));
  document.querySelector("#voice").dispatchEvent(new Event("change"));
  document.querySelector("#prompt").value = "A red fox pauses in a meadow at dusk. The grass sways gently as the camera slowly moves closer. Warm golden backlight, natural motion.";
  document.querySelector("#negative_prompt").value = "blurry, flicker, watermark, text";
  document.querySelector("#model").value = "ltx-2.3-q4";
  document.querySelector("#frames").value = "25";
  document.querySelector("#width").value = "512";
  document.querySelector("#height").value = "320";
  document.querySelector("#seed").value = "5";
  document.querySelector("#guidance").value = "3";
  document.querySelector("#guidance-value").textContent = "3.0";
  document.querySelector("#prompt").focus();
});

document.querySelector("#guidance").addEventListener("input", (event) => {
  document.querySelector("#guidance-value").textContent = Number(event.target.value).toFixed(1);
});

imageInput.addEventListener("change", () => {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  const file = imageInput.files[0];
  document.querySelector("#image-label").firstChild.textContent = file ? file.name : "Add an image ";
  const thumb = document.querySelector("#image-preview");
  if (file) {
    previewUrl = URL.createObjectURL(file);
    thumb.style.backgroundImage = `url("${previewUrl}")`;
    thumb.classList.add("has-image");
  } else {
    thumb.style.backgroundImage = "";
    thumb.classList.remove("has-image");
  }
});

document.querySelector("#voice").addEventListener("change", (event) => {
  const file = event.target.files[0];
  document.querySelector("#voice-label").firstChild.textContent = file ? file.name : "Add a voice clip ";
});

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function poll(id) {
  while (true) {
    await sleep(2000);
    const response = await fetch(`/api/jobs/${id}`);
    if (!response.ok) throw new Error("Couldn't read render status.");
    const job = await response.json();
    results.textContent = `${job.status.toUpperCase()} / ${job.stage}`;
    if (job.status === "failed") throw new Error(job.error || "Generation failed.");
    if (job.status === "complete") {
      stage.replaceChildren();
      const player = document.createElement("video");
      player.controls = true;
      player.playsInline = true;
      player.src = job.video;
      stage.append(player);
      const download = document.createElement("a");
      download.href = job.video;
      download.textContent = "Download video ↗";
      download.className = "download-link";
      results.replaceChildren(download);
      if (job.audio) {
        const audio = document.createElement("a");
        audio.href = job.audio;
        audio.textContent = "Download voice WAV ↗";
        audio.className = "download-link";
        results.append(audio);
      }
      return;
    }
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(form);
  if (!imageInput.files.length) data.delete("image");
  if (!document.querySelector("#voice").files.length) data.delete("voice");
  button.disabled = true;
  results.classList.remove("error");
  button.querySelector("span").textContent = "Working on your scene…";
  stage.innerHTML = '<div class="aperture working">✳</div><span class="standby">LIGHTS. CAMERA.<br>GENERATING.</span><small>This can take a while on a laptop.</small>';
  results.textContent = "SUBMITTING / Preparing your render";
  try {
    const response = await fetch("/api/jobs", { method: "POST", body: data });
    const job = await response.json();
    if (!response.ok) throw new Error(typeof job.detail === "string" ? job.detail : "Check your inputs.");
    await poll(job.id);
  } catch (error) {
    results.textContent = `ERROR / ${error.message}`;
    results.classList.add("error");
    stage.innerHTML = '<div class="aperture">✳</div><span class="standby">TAKE TWO?</span><small>Adjust your settings and try again.</small>';
  } finally {
    button.disabled = false;
    button.querySelector("span").textContent = "Generate my scene";
  }
});
