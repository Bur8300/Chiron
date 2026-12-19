import {test,expect} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
test("capture all implemented screens",async({page},info)=>{
let role="student",nameLogin=false;
const source={id:"s",course_id:"c",file_name:"Kimya · Ders notları.pdf",size_bytes:2400000,status:"ready"};
const course={id:"c",name:"Kimya 10",class_name:"10-A",subject:{id:"chem",name:"Kimya"},units:[{id:"u",name:"Kimyanın temel kanunları",topics:[{id:"t",name:"Kütlenin korunumu"},{id:"v",name:"Sabit oranlar"}]}]};
const student={id:"p",full_name:"Elif Aksoy",class_name:"10-A"};
await page.route("**/api/v1/**",route=>{
const path=new URL(route.request().url()).pathname;
if(nameLogin&&path.endsWith("/refresh"))return route.fulfill({status:401,json:{code:"unauthorized"}});
const job={id:"j",status:"done"};
let json:unknown=[];
if(path.endsWith("/refresh"))json={access_token:"token",token_type:"bearer",expires_in:900};
else if(path.endsWith("/me"))json={id:"user",portal_id:"OGR-1001",full_name:"Örnek Kullanıcı",role,subject:course.subject};
else if(path.endsWith("/assignments"))json={administrators:[{id:"a",full_name:"Ayşe Tunç"}],teachers:[{id:"t",full_name:"Murat Ercan",subject:course.subject,students:[student]}],unassigned_students:[]};
else if(path.endsWith("/students"))json=[{student,topics:[{topic:{id:"t",name:"Kimyasal bağlar"},subject:course.subject,success_rate:45},{topic:{id:"v",name:"Mol kavramı"},subject:course.subject,success_rate:82}]}];
else if(path.endsWith("/token-usage"))json=[{student,total_tokens:12400,request_count:12}];
else if(path.endsWith("/courses"))json=[course,{...course,id:"d",name:"Matematik 10"}];
else if(path.endsWith("/courses/c"))json=course;
else if(path.endsWith("/sources"))json=[source];
else if(path.endsWith("/questions"))json={items:[],next_cursor:null};
else if(path.endsWith("/summaries"))json=[{id:"sum",source_ids:["s"],created_at:"2026-12-18T10:00:00Z",job}];
else if(path.endsWith("/quizzes"))json=[{id:"quiz",source_ids:["s"],created_at:"2026-12-18T10:00:00Z",job,submitted:false}];
else if(path.endsWith("/current"))json={week_start:"2026-12-14",status:"ready",grades_read_at:"2026-12-14T03:00:00Z",items:[{topic:{id:"t",name:"Kimyasal bağlar"},course_id:"c",reason:"below_threshold",success_rate:45,class_average:null,hours:2,steps:[{kind:"review_topic",text:"İyonik ve kovalent bağları karşılaştır."},{kind:"practice_questions",text:"Bağ türleriyle ilgili soruları çöz."}]}]};
return route.fulfill({json});
});
for(const width of [1360,390,360]){
await page.setViewportSize({width,height:980});
for(const [name,path,r] of [["login","/giris","student"],["courses","/ogrenci/dersler","student"],["sources","/ogrenci/kaynaklar","student"],["questions","/ogrenci/soru-cevap","student"],["summaries","/ogrenci/ozetler","student"],["quizzes","/ogrenci/sinavlar","student"],["plan","/ogrenci/calisma-plani","student"],["teacher","/ogretmen/ogrenciler","teacher"],["admin","/yonetici/ogrenciler","administrator"],["assignments","/yonetici/hesaplar","administrator"],["account","/hesabim","administrator"]]){
nameLogin=name==="login"; role=r; await page.goto(path);await expect(page.locator("h1")).toBeVisible();await page.waitForTimeout(150);
if(name==="admin"||name==="teacher"){await expect(page.getByRole("table",{name:"Konu bazında başarı"})).toBeVisible();await expect(page.getByText("12.400")).toBeVisible()}
await page.screenshot({path:info.outputPath(name+"-"+width+".png"),fullPage:true,animations:"disabled"});
expect(await page.evaluate(()=>document.documentElement.scrollWidth),name).toBeLessThanOrEqual(width);
if(process.env.DESIGN_AUDIT==="1"){const a=await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa"]).analyze();expect(a.violations,name).toEqual([])}
}
}
});
