// Plain local calculation. Integer hundredths keep exact fits stable.
const form = document.querySelector("#estimate");
const lang = document.documentElement.lang;
const result = form.querySelector("output");
const meter = form.querySelector(".meter");
const statusLine = form.querySelector(".status");
const format = new Intl.NumberFormat(lang, { maximumFractionDigits: 2 });
const read = input => {
  const value = input.value.trim().replace(",", ".");
  if (!/^\d{1,5}(\.\d{1,2})?$/.test(value)) return null;
  const [whole, fraction = ""] = value.split(".");
  return Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
};

function calculate() {
  const [stock, job, reserve] = [...form.querySelectorAll("input")].map(input => {
    const value = read(input);
    input.setAttribute("aria-invalid", String(value === null || (input.name === "job" && !value)));
    return value;
  });
  const valid = stock !== null && job > 0 && reserve !== null;
  const copies = valid ? Math.floor(Math.max(0, stock - reserve) / job) : 0;
  result.textContent = valid ? format.format(copies) + "×" : "—";
  meter.style.setProperty("--used", (stock && valid ? (copies * job / stock * 100) : 0) + "%");
  const grams = format.format((valid && !copies ? job + reserve - stock : stock - copies * job) / 100);
  if (!valid) {
    statusLine.textContent = form.dataset.hint;
  } else {
    statusLine.textContent = (copies ? form.dataset.left : form.dataset.missing).replace("{}", grams);
  }
}
form.addEventListener("input", calculate);
form.addEventListener("submit", event => { event.preventDefault(); calculate(); });
calculate();
