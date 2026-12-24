import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../frontend/src/App";
const tree = {
  administrators: [{ id: "a", full_name: "Diğer Yönetici" }],
  teachers: [
    {
      id: "t",
      full_name: "Örnek Öğretmen",
      subject: { id: "c", name: "Kimya" },
      students: [{ id: "s", full_name: "Örnek Öğrenci", class_name: "10-A" }],
    },
    {
      id: "u",
      full_name: "Yeni Öğretmen",
      subject: { id: "c", name: "Kimya" },
      students: [],
    },
  ],
  unassigned_students: [],
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function mount(answer?: (r: Request) => Response | undefined) {
  const writes: Request[] = [];
  vi.stubGlobal("scrollTo", vi.fn());
  const fetch = vi.fn(async (r: Request) => {
    if (r.url.endsWith("/refresh"))
      return Response.json({
        access_token: "token",
        token_type: "bearer",
        expires_in: 900,
      });
    if (r.url.endsWith("/me"))
      return Response.json({
        id: "admin",
        role: "administrator",
        full_name: "Test",
        portal_id: "mock",
      });
    const answered = answer?.(r);
    if (answered) return answered;
    if (r.method !== "GET") {
      writes.push(r);
      return new Response(null, { status: 204 });
    }
    return Response.json(tree);
  });
  render(
    <MemoryRouter initialEntries={["/yonetici/hesaplar"]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );
  return writes;
}
test("teacher reassignment sends explicit selected IDs", async () => {
  const writes = mount();
  await userEvent.selectOptions(
    await screen.findByLabelText("Öğretmen · Örnek Öğrenci · Kimya"),
    "u",
  );
  await userEvent.click(screen.getByRole("button", { name: "Kaydet" }));
  await screen.findByText("Değişiklik kaydedildi.");
  expect(writes[0].url).toMatch(/students\/s\/teacher$/);
  expect(await writes[0].json()).toEqual({ teacher_id: "u" });
});
test("account deletion requires named confirmation and can be cancelled", async () => {
  const writes = mount();
  await userEvent.click(
    await screen.findByRole("button", { name: "Örnek Öğrenci hesabını sil" }),
  );
  await userEvent.click(screen.getByText("Vazgeç"));
  expect(writes).toHaveLength(0);
  await userEvent.click(
    screen.getByRole("button", { name: "Örnek Öğrenci hesabını sil" }),
  );
  await screen.findByText(/Örnek Öğrenci.*kaynakları/);
  await userEvent.click(screen.getByText("Silmeyi onayla"));
  await screen.findByText("Hesap silindi.");
  expect(writes[0].method).toBe("DELETE");
});
test("the import check starts again after a failed request", async () => {
  const job = { id: "j", type: "portal_import", created_at: "2026-12-24T09:00:00Z" };
  let checks = 0;
  mount((r) => {
    if (r.url.endsWith("/admin/imports"))
      return Response.json({ ...job, status: "waiting" }, { status: 202 });
    if (!r.url.endsWith("/jobs/j")) return undefined;
    checks += 1;
    return checks === 1
      ? new Response(null, { status: 503 })
      : Response.json({ ...job, status: "done" });
  });
  const start = await screen.findByRole<HTMLButtonElement>("button", {
    name: "Portaldan yeni hesapları al",
  });
  await userEvent.click(start);
  // The page asks for the job every 2 seconds.
  await screen.findByRole("alert", {}, { timeout: 4000 });
  expect(start.disabled).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: "Listeyi yenile" }));
  await screen.findByText("İçe aktarma tamamlandı", {}, { timeout: 4000 });
  expect(start.disabled).toBe(false);
}, 10_000);
test("teacher transfer warns that the students remain", async () => {
  const writes = mount();
  await userEvent.click(
    await screen.findByRole("tab", { name: "Öğretmenler" }),
  );
  await userEvent.selectOptions(
    screen.getByLabelText("Yönetici · Örnek Öğretmen"),
    "a",
  );
  await screen.findByText(/Öğrenciler mevcut yöneticisinde kalır/);
  await userEvent.click(screen.getByText("Kaydet"));
  await screen.findByText("Değişiklik kaydedildi.");
  expect(writes[0].url).toMatch(/teachers\/t\/administrator$/);

  // access-privacy.md §7.4: deleting a teacher warns about shared sources & quiz assignments.
  await userEvent.click(screen.getByRole("button", { name: "Örnek Öğretmen hesabını sil" }));
  await screen.findByText(
    /paylaştığı kaynaklar, özetler, sınav atamaları ve çalışma planı notları silinecek/,
  );
  await userEvent.click(screen.getByText("Vazgeç"));
});
