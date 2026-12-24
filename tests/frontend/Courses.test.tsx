import "./dialog";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { test, expect, vi, afterEach } from "vitest";
import App from "../../frontend/src/App";

const courses = [
  { id: "a", name: "Fizik", class_name: "10-A" },
  { id: "b", name: "Kimya", class_name: "10-A" },
];
const source = {
  id: "s",
  course_id: "a",
  file_name: "kitap.pdf",
  status: "ready",
  size_bytes: 4200,
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function mount(
  handle: (r: Request) => Response | Promise<Response>,
  path = "/ogrenci/kaynaklar",
  items = courses,
) {
  vi.stubGlobal("scrollTo", vi.fn());
  const fetch = vi.fn(async (r: Request) => {
    if (r.url.endsWith("/refresh"))
      return Response.json({
        access_token: "test",
        token_type: "bearer",
        expires_in: 900,
      });
    if (r.url.endsWith("/me"))
      return Response.json({
        id: "1",
        portal_id: "mock",
        role: "student",
        full_name: "Test",
      });
    if (r.url.endsWith("/courses")) return Response.json(items);
    return handle(r);
  });
  render(
    <MemoryRouter initialEntries={[path]}>
      <App fetch={fetch} />
    </MemoryRouter>,
  );
  return fetch;
}
test("course detail lists topics and preserves the course on the source page", async () => {
  mount(
    (r) =>
      r.url.endsWith("/b")
        ? Response.json({
            ...courses[1],
            units: [
              { id: "u", name: "Madde", topics: [{ id: "t", name: "Mol" }] },
            ],
          })
        : Response.json([]),
    "/ogrenci/dersler",
  );
  await userEvent.click(await screen.findByRole("button", { name: /Kimya/ }));
  await screen.findByText("Mol");
  // The page breaks long words anywhere, so the number needs a fixed width ("01", not "0" and "1").
  const number = screen.getByText("01");
  expect(number.classList.contains("shrink-0")).toBe(true);
  expect(number.classList.contains("whitespace-nowrap")).toBe(true);
  await userEvent.click(screen.getByRole("link", { name: /Kaynakları yönet/ }));
  await screen.findByLabelText("Dosya seç");
  expect((screen.getByLabelText("Ders") as HTMLSelectElement).value).toBe("b");
});
test("an unassigned student sees the administrator handoff", async () => {
  mount(() => Response.json([]), "/ogrenci/dersler", []);
  await screen.findByText(/yöneticinle iletişime geç/);
});
test("validates the file before submitting to the selected course", async () => {
  let submitted = "";
  mount(async (r) => {
    if (r.method === "POST") {
      submitted = r.url;
      return Response.json(
        { ...source, status: "processing" },
        { status: 202 },
      );
    }
    if (r.url.endsWith("/sources/s")) return Response.json(source);
    return Response.json([]);
  });
  const picker = await screen.findByLabelText("Dosya seç");
  const u = userEvent.setup({ applyAccept: false });
  await u.upload(picker, new File(["text"], "bad.doc"));
  await screen.findByText(/Yalnızca PDF, DOCX veya PPTX/);
  const large = new File(["x"], "large.pdf", { type: "application/pdf" });
  Object.defineProperty(large, "size", { value: 32000001 });
  await u.upload(picker, large);
  await screen.findByText(/32 MB sınırını/);
  expect(submitted).toBe("");
  // FR-14 (#168): Word and PowerPoint files pass the check too.
  await u.upload(picker, new File(["PK"], "notlar.docx"));
  expect(screen.queryByText(/Yalnızca PDF/)).toBeNull();
  await u.upload(
    picker,
    new File(["%PDF-1.7"], "kitap.pdf", { type: "application/pdf" }),
  );
  await u.click(screen.getByRole("button", { name: "Yükle" }));
  await screen.findByText("İşleniyor");
  expect(submitted).toMatch(/courses\/a\/sources$/);
  await screen.findByText("Hazır", {}, { timeout: 5500 });
});
test("failed sources show the reason and deletion requires confirmation", async () => {
  const fetch = mount((r) =>
    r.method === "DELETE"
      ? new Response(null, { status: 204 })
      : Response.json([
          { ...source, status: "failed", failure_message: "Metin okunamadı." },
        ]),
  );
  await screen.findByText("Metin okunamadı.");
  await userEvent.click(
    screen.getByRole("button", { name: /kitap.pdf.*sil/i }),
  );
  await userEvent.click(screen.getByRole("button", { name: "Vazgeç" }));
  expect(fetch.mock.calls.some(([r]) => r.method === "DELETE")).toBe(false);
  await userEvent.click(
    screen.getByRole("button", { name: /kitap.pdf.*sil/i }),
  );
  await userEvent.click(screen.getByRole("button", { name: "Silmeyi onayla" }));
  await waitFor(() => expect(screen.queryByText("kitap.pdf")).toBeNull());
  expect(fetch.mock.calls.filter(([r]) => r.method === "DELETE")).toHaveLength(
    1,
  );
});
test("a lost response refreshes the list without repeating the POST", async () => {
  let posted = false;
  const fetch = mount((r) => {
    if (r.method === "POST") {
      posted = true;
      throw new Error("offline");
    }
    return Response.json(posted ? [source] : []);
  });
  await userEvent.upload(
    await screen.findByLabelText("Dosya seç"),
    new File(["%PDF-"], "kitap.pdf", { type: "application/pdf" }),
  );
  await userEvent.click(screen.getByRole("button", { name: "Yükle" }));
  await screen.findByText("Hazır");
  expect(
    fetch.mock.calls.filter(
      ([r]) => r.method === "POST" && r.url.endsWith("/sources"),
    ),
  ).toHaveLength(1);
});
test("a full course cannot upload a 21st file", async () => {
  mount(() =>
    Response.json(
      Array.from({ length: 20 }, (_, i) => ({ ...source, id: String(i) })),
    ),
  );
  await screen.findByText(/20 kaynak sınırına/);
  expect(
    (screen.getByLabelText("Dosya seç") as HTMLInputElement).disabled,
  ).toBe(true);
});

test("teacher sources are separate and cannot be downloaded or deleted", async () => {
  mount(() =>
    Response.json([
      source,
      {
        ...source,
        id: "t",
        file_name: "Ders.pdf",
        shared_by: { id: "teacher", full_name: "Test" },
      },
    ]),
  );
  await screen.findByText("kitap.pdf");
  expect(screen.queryByText("Ders.pdf")).toBeNull();
  await userEvent.click(
    screen.getByRole("button", { name: "Öğretmen kaynakları" }),
  );
  await screen.findByText("Ders.pdf");
  expect(screen.queryByText("kitap.pdf")).toBeNull();
  expect(screen.queryByRole("button", { name: /^(İndir|Sil)$/ })).toBeNull();
});
test("each source tab has its own text when it is empty", async () => {
  mount(() => Response.json([]));
  await screen.findByText("Bu derse henüz kaynak yüklemedin.");
  await userEvent.click(
    screen.getByRole("button", { name: "Öğretmen kaynakları" }),
  );
  await screen.findByText("Öğretmenin bu derse henüz kaynak paylaşmadı.");
  expect(screen.queryByText("Bu derse henüz kaynak yüklemedin.")).toBeNull();
  await userEvent.click(
    screen.getByRole("button", { name: "Kendi kaynaklarım" }),
  );
  await screen.findByText("Bu derse henüz kaynak yüklemedin.");
});
