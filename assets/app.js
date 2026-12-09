(function () {
  const figures = window.MICRO_BIO_FIGURES || [];
  const grid = document.getElementById("grid");
  const empty = document.getElementById("empty");
  const q = document.getElementById("q");
  const venue = document.getElementById("venue");
  const year = document.getElementById("year");
  const pattern = document.getElementById("pattern");
  const countEl = document.getElementById("count");

  function unique(key) {
    return [...new Set(figures.map((f) => f[key]).filter(Boolean))].sort();
  }

  function fillSelect(el, values, allLabel) {
    el.innerHTML = "";
    const optAll = document.createElement("option");
    optAll.value = "";
    optAll.textContent = allLabel;
    el.appendChild(optAll);
    values.forEach((v) => {
      const opt = document.createElement("option");
      opt.value = String(v);
      opt.textContent = String(v);
      el.appendChild(opt);
    });
  }

  fillSelect(venue, unique("venue"), "全部期刊");
  fillSelect(year, unique("year"), "全部年份");
  fillSelect(pattern, unique("pattern"), "全部模式");

  function render() {
    const query = (q.value || "").trim().toLowerCase();
    const filtered = figures.filter((f) => {
      if (venue.value && f.venue !== venue.value) return false;
      if (year.value && String(f.year) !== year.value) return false;
      if (pattern.value && f.pattern !== pattern.value) return false;
      if (!query) return true;
      const blob = [f.title, (f.authors || []).join(" "), f.venue, f.doi]
        .join(" ")
        .toLowerCase();
      return blob.includes(query);
    });

    countEl.textContent = String(filtered.length);
    grid.innerHTML = "";
    if (!filtered.length) {
      empty.hidden = false;
      return;
    }
    empty.hidden = true;
    filtered.forEach((f) => {
      const a = document.createElement("a");
      a.className = "card";
      a.href = f.paper_url || f.image || "#";
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.innerHTML = `
        <img src="${f.image || ""}" alt="${(f.title || "").replace(/"/g, "&quot;")}" loading="lazy" />
        <div class="meta">
          <div class="venue">${f.venue || ""} · ${f.year || ""} · ${f.pattern || "unlabeled"}</div>
          <div class="title">${f.title || ""}</div>
        </div>`;
      grid.appendChild(a);
    });
  }

  [q, venue, year, pattern].forEach((el) => el.addEventListener("input", render));
  render();
})();
