// 以 Playwright CLI run-code 執行；請使用獨立測試服務。
// 測試圖片為一般色塊，固定回覆只驗證介面，不代表選票判定。
async (page) => {
  if (new URL(page.url()).port !== '18771') throw new Error('請先開啟 18771 測試服務。');
  const checks = [];
  const local = path => new URL(path, page.url()).href;
  const check = (value, name) => { if (!value) throw new Error(name); checks.push(name); };
  const idle = () => page.waitForFunction(() => document.querySelector('#workspace').getAttribute('aria-busy') === 'false');
  await page.unrouteAll({behavior: 'ignoreErrors'});
  await page.reload(); await idle();
  await page.setViewportSize({width:1440,height:1000});
  const config = await (await page.request.get(local('/api/config'))).json();
  check(!config.modules.generator.ready && !config.modules.analyzer.ready, '預設不載入生成或辨識模組');
  check(await page.locator('#pane-upload').isVisible(), '未接生成模組時預設顯示上傳');
  check(await page.locator('#generate').isDisabled() && await page.locator('#analyze').isDisabled(), '未接模組的按鈕停用');
  check(await page.locator('#scenario').count() === 0, '介面不內建生成情境選單');
  await page.locator('#tab-generate').click();
  check((await page.locator('#generator-status').innerText()).includes('尚未連接'), '生成入口說明串接狀態');
  await page.locator('#tab-upload').click();
  const base64 = await page.evaluate(() => {
    const canvas = document.createElement('canvas'); canvas.width=320; canvas.height=200;
    const context=canvas.getContext('2d'); context.fillStyle='#e7efea'; context.fillRect(0,0,320,200);
    context.fillStyle='#28463c'; context.font='24px sans-serif'; context.fillText('UI TEST IMAGE',45,110);
    return canvas.toDataURL('image/png').split(',')[1];
  });
  const image=Buffer.from(base64,'base64');
  const input = page.locator('#image-input');
  await input.setInputFiles({name:'介面測試圖.png',mimeType:'image/png',buffer:image});
  await page.locator('#enlarge').waitFor({state:'visible'}); await idle();
  check(await page.locator('#result-badge').innerText() === '尚未辨識', '上傳後不預設分類');
  check(await page.locator('#expected-box').isHidden(), '上傳圖沒有生成標註');
  check(await page.locator('#analyze').isDisabled() && await page.locator('#open-review').isEnabled(), '未接辨識模組仍可人工複檢');
  await page.locator('#enlarge').click();
  check(await page.locator('#image-dialog').isVisible(), '圖片可放大');
  await page.keyboard.press('Escape');
  await page.locator('#open-review').click();
  await page.locator('#review-classification').selectOption('valid');
  await page.locator('#save-review').click();
  check(await page.locator('#review-dialog').isVisible(), '有效結果必須選候選人');
  await page.locator('#review-candidate').selectOption('0');
  const reference='測試用依據 <b>test</b>';
  await page.locator('#review-rule-input').fill(reference);
  await page.locator('#review-note-input').fill('介面欄位測試');
  await page.locator('#save-review').click(); await page.locator('#review-dialog').waitFor({state:'hidden'}); await idle();
  check(await page.locator('#review-rule').innerText() === '依據：'+reference, '複檢依據以純文字顯示');
  check(await page.locator('#result-badge').innerText() === '尚未辨識', '人工結果與系統判定分開');
  const records=await (await page.request.get(local('/api/ballots'))).json();
  const first=records.ballots[0];
  await input.setInputFiles({name:'非圖片.png',mimeType:'image/png',buffer:Buffer.from('invalid image')});
  await page.locator('#feedback').filter({hasText:'無法讀取'}).waitFor(); await idle();
  check(await page.locator('#image-name').innerText() === '介面測試圖.png', '無效上傳保留現有紀錄');
  for (const format of ['csv','json']) {
    const event=page.waitForEvent('download');
    await page.locator('#export-'+format).click();
    const download=await event; await download.saveAs('output/playwright/操作紀錄.'+format); await idle();
    check(!await download.failure(), format.toUpperCase()+'下載完成');
  }
  const exported=await (await page.request.get(local('/api/export?format=json'))).json();
  const saved=exported.ballots.find(row=>row.id===first.id);
  check(exported.schema_version==='2.0' && saved.review.rule_reference===reference && saved.analysis===null, '匯出版本與複檢依據正確');
  await input.setInputFiles({name:'第二張介面測試圖.png',mimeType:'image/png',buffer:image});
  await page.locator('#image-name').filter({hasText:'第二張'}).waitFor(); await idle();
  let releaseImage;
  const barrier=new Promise(resolve=>{releaseImage=resolve;});
  await page.route('**'+first.image_url,async route=>{await barrier;await route.continue();});
  await page.getByRole('button',{name:'檢視 '+first.filename,exact:true}).first().focus();
  await page.keyboard.press('Enter');
  check(await page.locator('#enlarge').isHidden() && await page.locator('#open-review').isDisabled(), '換圖等待時隱藏舊圖並停用複檢');
  check(await page.locator('#preview-title').evaluate(el=>el===document.activeElement), '歷史檢視後移動鍵盤焦點');
  releaseImage();await page.locator('#enlarge').waitFor({state:'visible'});await page.unroute('**'+first.image_url);
  // 模組狀態與回覆由測試替身提供，不寫入服務的辨識結果。
  let generatorReady=true, analyzerReady=false;
  await page.route('**/api/config',route=>route.fulfill({json:{...config,modules:{
    generator:{name:'UI test generator',ready:generatorReady,message:generatorReady?'生成模組已就緒。':'生成模組尚未就緒。'},
    analyzer:{name:'UI test analyzer',ready:analyzerReady,message:analyzerReady?'辨識模組已就緒。':'辨識模組尚未就緒。'}
  }}}));
  await page.reload();await idle();
  check(await page.locator('#generate').isEnabled() && await page.locator('#analyze').isDisabled(), '只接生成模組時獨立啟用');
  generatorReady=false;analyzerReady=true;
  await page.reload();await idle();
  check(await page.locator('#generate').isDisabled() && await page.locator('#analyze').isEnabled(), '只接辨識模組時獨立啟用');
  await page.locator('#tab-generate').click();
  check(await page.locator('#generator-status').innerText()==='生成模組尚未就緒。', '顯示已載入但未就緒的模組訊息');
  generatorReady=true;
  await page.reload();await idle();
  const generated={...first,id:'ui-test-record',source:'generated',filename:'組員模組回覆測試.png',review:null,
    expected:{classification:'valid',candidate:1,rule_reference:'測試標註依據'}};
  let releaseGenerate;
  const generateBarrier=new Promise(resolve=>{releaseGenerate=resolve;});
  await page.route('**/api/generate',async route=>{await generateBarrier; await route.fulfill({json:generated});});
  await page.locator('#generate').click();
  check(await page.locator('#generate').isDisabled() && await input.isDisabled(), '生成中阻擋重複輸入');
  releaseGenerate();await idle();await page.locator('#enlarge').waitFor({state:'visible'});
  await page.locator('#expected-box summary').click();
  check((await page.locator('#expected-rule').innerText()).includes('測試標註依據'), '顯示生成模組的標註依據');
  check(await page.locator('#result-badge').innerText()==='尚未辨識', '標註不代替辨識結果');
  let analysis={classification:'valid',candidate:1,confidence:0,reason:'',engine:'UI test',rule_reference:'測試判定依據'};
  await page.route('**/api/ballots/ui-test-record/analyze',route=>route.fulfill({json:{...generated,analysis}}));
  await page.locator('#analyze').click();await idle();
  check(await page.locator('#result-confidence').innerText()==='0.0%', '零信心度正常顯示');
  check(await page.locator('#result-rule').innerText()==='測試判定依據', '辨識依據正常顯示');
  check(await page.locator('#result-description').innerText()==='模組未提供判定說明。', '空原因正常顯示');
  for (const [classification,label] of [['invalid','無效票'],['uncertain','待人工複檢']]) {
    analysis={classification,candidate:null,confidence:null,reason:'固定測試回覆',engine:'UI test',rule_reference:''};
    await page.locator('#analyze').click();await idle();
    check(await page.locator('#result-badge').innerText()===label && await page.locator('#result-rule').innerText()==='未提供', label+'與空依據顯示正確');
  }
  await page.unrouteAll({behavior:'ignoreErrors'});await page.reload();await idle();
  check(await page.locator('#result-badge').innerText()==='尚未辨識' && await page.locator('#analyze').isDisabled(), '移除替身後恢復真實狀態');
  await page.locator('#rules-reference summary').click();
  check(await page.locator('#rules-reference a').count()===2 && (await page.locator('#rules-reference').innerText()).includes('不是法定票種'), '提供中選會來源及待複檢說明');
  for (const [width,height] of [[1920,1080],[1440,900],[1280,720],[768,1024],[375,667],[667,375]]) {
    await page.setViewportSize({width,height});
    check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth), width+'×'+height+'無水平溢出');
  }
  await page.setViewportSize({width:375,height:667});
  await page.screenshot({path:'output/playwright/介面_手機.png',fullPage:true});
  await page.setViewportSize({width:1440,height:1000});
  await page.screenshot({path:'output/playwright/介面_桌面.png',fullPage:true});
  const response=await page.request.get(local('/presentation/%E4%BB%8B%E9%9D%A2%E4%BB%8B%E7%B4%B9.html'));
  check(response.status()===200, 'HTML簡報連結可用');
  return {passed:checks.length,checks};
}
