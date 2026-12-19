import AxeBuilder from "@axe-core/playwright";
import {expect,test} from "@playwright/test";
test("administrator assignments fit a phone and deletion can be cancelled",async({page},info)=>{
await page.setViewportSize({width:360,height:900});
await page.route("**/api/v1/**",route=>{
const url=route.request().url();
return route.fulfill({json:url.endsWith("refresh")?{access_token:"token",token_type:"bearer",expires_in:900}:url.endsWith("/me")?{id:"a",role:"administrator",portal_id:"mock",full_name:"Test"}:{administrators:[{id:"b",full_name:"Diğer Yönetici"}],teachers:[{id:"t",full_name:"Murat Ercan",subject:{id:"c",name:"Kimya"},students:[{id:"s",full_name:"Elif Aksoy",class_name:"10-A"}]}],unassigned_students:[]}});
});
await page.goto("/yonetici/hesaplar");
await page.getByRole("button",{name:"Elif Aksoy hesabını sil"}).click();
await expect(page.getByText(/Elif Aksoy hesabı, kaynakları/)).toBeVisible();
await page.getByText("Vazgeç").click();
expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
await page.screenshot({path:info.outputPath("accounts.png"),fullPage:true});
const result=await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa"]).analyze();
expect(result.violations).toEqual([]);
});
