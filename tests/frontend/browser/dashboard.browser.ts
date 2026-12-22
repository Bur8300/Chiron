import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

for (const role of ["teacher", "administrator"]) {
  test(
    role + " dashboard supports keyboard details and small screens",
    async ({ page }, info) => {
      const teacher = role === "teacher";
      const chem = { id: "chem", name: "Kimya" };
      const students = ["Elif Aksoy", "Irmak Yıldırım", "Defne Çelik"].map(
        (full_name, i) => ({
          id: String(i),
          class_name: i === 2 ? "10-B" : "10-A",
          full_name,
        }),
      );
      const rows = students.map((student, i) => ({
        student,
        topics: [
          {
            subject: chem,
            topic: { id: "a", name: "Kimyasal bağlar" },
            success_rate: [45, 88, 76][i],
          },
          {
            subject: teacher ? chem : { id: "math", name: "Matematik" },
            topic: { id: "b", name: teacher ? "Mol kavramı" : "Denklemler" },
            success_rate: [72, 74, 92][i],
          },
        ],
      }));
      await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        const json = path.endsWith("/refresh")
          ? { access_token: "token", token_type: "bearer", expires_in: 900 }
          : path.endsWith("/me")
            ? {
                id: "staff",
                full_name: "Örnek Kullanıcı",
                portal_id: "demo",
                role,
                subject: teacher ? chem : undefined,
              }
            : path.endsWith("/students")
              ? rows
              : path.endsWith("/students/0")
                ? rows[0]
                : students.map((student, i) => ({
                    student,
                    total_tokens: [12400, 8150, 0][i],
                    request_count: [12, 8, 0][i],
                  }));
        return route.fulfill({ json });
      });
      await page.goto(
        teacher ? "/ogretmen/ogrenciler" : "/yonetici/ogrenciler",
      );
      await expect(
        page.getByRole("table", { name: "Konu bazında başarı" }),
      ).toBeVisible();
      for (const width of [360, 1360]) {
        await page.setViewportSize({ width, height: 960 });
        await page.screenshot({
          path: info.outputPath(role + width + ".png"),
          fullPage: true,
          animations: "disabled",
        });
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth),
        ).toBeLessThanOrEqual(width);
        const result = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
          .analyze();
        expect(result.violations).toEqual([]);
      }
      const button = page.getByRole("button", { name: /Elif Aksoy/ });
      await button.focus();
      await page.keyboard.press("Enter");
      await expect(
        page.getByRole("button", { name: "Listeye dön" }),
      ).toBeFocused();
      await expect(page.getByText("%45")).toBeVisible();
      await page.keyboard.press("Enter");
      await expect(button).toBeFocused();
    },
  );
}
