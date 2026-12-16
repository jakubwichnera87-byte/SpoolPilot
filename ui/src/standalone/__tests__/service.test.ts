import { expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/service_history.json";
import { editService, forPrinter, serviceHistory, serviceProgress, updateServiceItems } from "../serviceHistory";
import { phoneBackup, readBackup } from "../backup";

it("uses server pct_worn and preserves service history for each printer", () => {
  const snapshot = phoneBackup(readBackup(JSON.stringify(fixture)));
  const items = snapshot.maintenance_items!;
  expect(forPrinter(items, 8).map(i => i.id)).toEqual([31, 32]);
  expect(serviceProgress(items[0]!)).toEqual({ since: 42.5, pct: 85, left: 7.5, due: false, soon: true });
  expect(serviceProgress(items[1]!)).toMatchObject({ left: -12.5, due: true, soon: false });
  expect(serviceHistory(snapshot.maintenance_logs!, 8).map(e => e.id)).toEqual([1]);
  expect(updateServiceItems(items, [items[0]!], 8).map(i => i.id)).toEqual([44,31]);
});

it("keeps the creation receipt and baseline while editing a task offline", () => {
  const task = editService(fixture.new_task, undefined, fixture.printer_config, -22, "add");
  expect(task).toMatchObject({ creation_op_id: "add", id: -22, last_performed_hours: 62.5, hours_remaining: 25.5 });
  const changed = editService({ ...fixture.new_task, interval_hours: 12 }, task,
    { ...fixture.printer_config, total_print_hours: 77.5 }, -23, "edit");
  expect(changed).toMatchObject({ creation_op_id: "add", id: -22, hours_remaining: -3, status: "due" });
  expect(() => editService({ ...fixture.new_task, name: " " }, task, fixture.printer_config, -24, "bad")).toThrow();
});
