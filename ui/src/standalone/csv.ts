export type CsvCell = number | string | null | undefined;

export function spreadsheet(rows: CsvCell[][], language: string) {
  const polish = language === "pl";
  const separator = polish ? ";" : ",";
  function encode(value: CsvCell) {
    if (value == null) return "";
    if (typeof value === "number") {
      if (!Number.isFinite(value)) return "";
      return polish ? String(value).replace(".", ",") : String(value);
    }
    const clean = String(value).replace(/[\r\n\t]+/g, " ").replace(/\p{Cc}/gu, "");
    // Quoting alone does not stop Excel or LibreOffice evaluating a cell as a formula.
    const safe = /^[\s\p{Cf}]*[=+@\-＝＋＠－]/u.test(clean) ? "'" + clean : clean;
    return '"' + safe.replace(/"/g, '""') + '"';
  }
  return "\uFEFF" + rows.map(row => row.map(encode).join(separator)).join("\r\n") + "\r\n";
}
