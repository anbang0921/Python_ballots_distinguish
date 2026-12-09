// 以 Playwright CLI run-code 執行，僅允許獨立測試服務 18771。
async (page) => {
  if (new URL(page.url()).port !== '18771') throw new Error('請先開啟 18771 測試服務。');
  const checks = [], errors = [];
  const check = (value, name) => { if (!value) throw new Error(name); checks.push(name); };
  const local = path => new URL(path, page.url()).href;
  const idle = () => page.waitForFunction(() => document.querySelector('#workspace').getAttribute('aria-busy') === 'false');
  const recover = async () => { await page.locator('#refresh-state').click(); await idle(); };
  const pageError = error => errors.push(error.message);
  page.on('pageerror', pageError);
  await page.unrouteAll({behavior:'ignoreErrors'});
  await page.evaluate(() => { window.__ballotResilienceResult = {status:'running'}; });
  await page.setViewportSize({width:1440,height:1000});
  const baseline = (await (await page.request.get(local('/api/ballots'))).json()).ballots.length;
  await page.route('**/api/ballots', route => route.fulfill({status:503,json:{error:{code:'test_failure',message:'測試：紀錄讀取失敗'}}}));
  await page.reload(); await idle();
  check(await page.locator('#image-input').isDisabled(), '首次紀錄讀取失敗時禁止新增資料');
  await page.unroute('**/api/ballots'); await recover();
  check(await page.locator('#image-input').isEnabled() && Number(await page.locator('#history-count').innerText()) === baseline, '同步恢復後載入全部紀錄');

  const base64 = await page.evaluate(() => {
    const canvas = document.createElement('canvas'); canvas.width=900; canvas.height=1400;
    const ctx=canvas.getContext('2d'); ctx.fillStyle='#edf3ee'; ctx.fillRect(0,0,900,1400);
    ctx.strokeStyle='#a6bdb0';
    for(let x=50;x<900;x+=100){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,1400);ctx.stroke();}
    ctx.fillStyle='#28463c'; ctx.font='48px sans-serif'; ctx.fillText('UI RESILIENCE TEST',180,700);
    return canvas.toDataURL('image/png').split(',')[1];
  });
  const filename = '操作恢復測試-'+Date.now()+'.png';
  await page.locator('#image-input').setInputFiles({name:filename,mimeType:'image/png',buffer:Buffer.from(base64,'base64')});
  await idle(); await page.locator('#enlarge').waitFor({state:'visible'});
  const record=(await (await page.request.get(local('/api/ballots'))).json()).ballots[0];
  const reviewUrl = '**/api/ballots/'+record.id+'/review';
  await page.locator('#open-review').click();
  check(await page.locator('#review-image').evaluate(image=>image.complete && image.naturalWidth===900), '複檢可直接對照原圖');
  await page.locator('#review-classification').selectOption('valid');
  await page.locator('#review-candidate').selectOption('2');
  await page.locator('#review-note-input').fill('保留這段尚未儲存的草稿');
  await page.locator('#review-enlarge').click();
  const initialWidth=await page.locator('#large-image').evaluate(el=>el.getBoundingClientRect().width);
  await page.locator('#zoom-in').click(); await page.locator('#zoom-in').click();
  check(await page.locator('#zoom-value').innerText()==='200%' && await page.locator('#large-image').evaluate(el=>el.getBoundingClientRect().width)>initialWidth*1.9, '圖片縮放會增加實際檢視尺寸');
  await page.locator('#zoom-fit').click();
  check(await page.locator('#zoom-value').innerText()==='100%', '圖片可恢復符合視窗');
  await page.keyboard.press('Escape');
  check(await page.locator('#review-dialog').isVisible() && await page.locator('#review-note-input').inputValue()==='保留這段尚未儲存的草稿', '關閉放大圖後保留複檢草稿');
  page.once('dialog', dialog=>dialog.dismiss()); await page.locator('#close-review').click();
  check(await page.locator('#review-dialog').isVisible(), '取消放棄修改時保留複檢視窗');
  page.once('dialog', dialog=>dialog.accept()); await page.locator('#close-review').click();
  check(await page.locator('#review-dialog').isHidden(), '確認放棄修改後可關閉');
  await page.locator('#open-review').click();
  await page.locator('#review-classification').selectOption('valid');
  await page.locator('#review-candidate').selectOption('2');
  await page.locator('#review-note-input').fill('儲存中的內容');
  let releaseSave, seenSave;
  const pendingSave=new Promise(resolve=>{releaseSave=resolve;});
  const saveStarted=new Promise(resolve=>{seenSave=resolve;});
  await page.route(reviewUrl, async route=>{seenSave(); await pendingSave; await route.continue();});
  await page.locator('#save-review').click(); await saveStarted;
  check(await page.locator('#review-note-input').isDisabled() && await page.locator('#review-classification').isDisabled() && await page.locator('#review-candidate').isDisabled(), '儲存期間鎖定所有複檢欄位');
  await page.keyboard.press('Escape');
  check(await page.locator('#review-dialog').isVisible() && await page.locator('#close-review').isDisabled(), '儲存期間不會關閉視窗');
  releaseSave(); await idle(); await page.locator('#review-dialog').waitFor({state:'hidden'}); await page.unroute(reviewUrl);
  const saved=(await (await page.request.get(local('/api/ballots'))).json()).ballots.find(row=>row.id===record.id);
  check(saved.review.note==='儲存中的內容' && saved.review.candidate===2 && saved.analysis===null, '儲存內容一致且不影響系統判定');

  await page.locator('#open-review').click(); await page.locator('#review-note-input').fill('回應異常時仍保留');
  await page.route(reviewUrl, route=>route.fulfill({status:200,contentType:'application/json',body:'not json'}));
  await page.locator('#save-review').click(); await idle();
  check(await page.locator('#save-review').isDisabled() && await page.locator('#review-refresh').isVisible() && await page.locator('#review-note-input').inputValue()==='回應異常時仍保留', '異常回應不會丟失草稿或允許盲目重送');
  await page.unroute(reviewUrl);
  await page.locator('#review-refresh').click(); await idle();
  check(await page.locator('#save-review').isEnabled() && await page.locator('#review-note-input').inputValue()==='回應異常時仍保留', '重新同步後可繼續儲存原草稿');

  await page.clock.install();
  let timeoutSeen, releaseTimeout;
  const timeoutStarted=new Promise(resolve=>{timeoutSeen=resolve;});
  const timeoutBarrier=new Promise(resolve=>{releaseTimeout=resolve;});
  await page.route(reviewUrl, async route=>{timeoutSeen(); await timeoutBarrier; await route.abort().catch(()=>{});});
  await page.locator('#save-review').click(); await timeoutStarted;
  await page.clock.fastForward(90001); await idle();
  check((await page.locator('#review-error').innerText()).includes('逾時') && await page.locator('#review-note-input').isEnabled(), '逾時會結束忙碌狀態並保留可編輯草稿');
  check(await page.locator('#save-review').isDisabled() && await page.locator('#close-review').isEnabled(), '逾時須同步後再存檔，但可以離開');
  releaseTimeout(); await page.unroute(reviewUrl);
  await page.clock.resume();
  const liveHistory=await (await page.request.get(local('/api/ballots'))).json();
  await page.route('**/api/ballots',route=>route.fulfill({json:{...liveHistory,pending_operations:1}}));
  await page.locator('#review-refresh').click(); await idle();
  check(await page.locator('#save-review').isDisabled() && (await page.locator('#review-error').innerText()).includes('仍有操作'), '舊請求未完成時同步仍不解除寫入鎖');
  await page.unroute('**/api/ballots');
  await page.locator('#review-refresh').click(); await idle();
  await page.locator('#save-review').click(); await idle(); await page.locator('#review-dialog').waitFor({state:'hidden'});
  check((await page.locator('#review-note').innerText())==='回應異常時仍保留', '逾時恢復後成功儲存草稿');

  await page.route('**'+record.image_url+'*', route=>route.abort());
  await page.reload(); await idle(); await page.locator('#retry-image').waitFor({state:'visible'});
  check(await page.locator('#open-review').isDisabled(), '圖片載入失敗時禁止對錯圖複檢');
  await page.unroute('**'+record.image_url+'*'); await page.locator('#retry-image').click();
  await page.locator('#enlarge').waitFor({state:'visible'});
  check(await page.locator('#open-review').isEnabled(), '重試同一張圖片成功後恢復複檢');

  await page.locator('#history-search').fill(filename);
  check(await page.locator('#history-body tr').count()===1, '檔名搜尋只顯示符合的紀錄');
  await page.locator('#history-filter').selectOption('valid');
  check(await page.locator('#history-empty').isVisible(), '篩選依系統結果，不混用人工結果');
  const downloadEvent=page.waitForEvent('download'); await page.locator('#export-zip').click();
  const download=await downloadEvent; await download.saveAs('output/playwright/完整操作紀錄.zip'); await idle();
  check(!await download.failure(), '篩選無結果時仍可下載完整ZIP');
  const exportPayload=await (await page.request.get(local('/api/export?format=json'))).json();
  check(exportPayload.ballots.length===baseline+1, '匯出包含未顯示的全部紀錄');
  await page.locator('#history-filter').selectOption('all');

  for(const [width,height] of [[1440,900],[768,1024],[375,667],[667,375]]){
    await page.setViewportSize({width,height}); await page.locator('#open-review').click();
    check(await page.locator('#review-dialog').evaluate(el=>el.scrollWidth<=el.clientWidth && el.getBoundingClientRect().left>=0 && el.getBoundingClientRect().right<=innerWidth), width+'×'+height+'複檢視窗無水平裁切');
    await page.locator('#save-review').scrollIntoViewIfNeeded();
    check(await page.locator('#save-review').isVisible(), width+'×'+height+'可捲動至儲存按鈕');
    if(width===1440 || width===375) await page.screenshot({path:'output/playwright/複檢_'+width+'.png'});
    await page.locator('#close-review').click();
  }
  await page.setViewportSize({width:1440,height:1000});
  page.once('dialog',dialog=>dialog.dismiss()); await page.getByRole('button',{name:'移除 '+filename,exact:true}).click();
  check(Number(await page.locator('#history-count').innerText())===baseline+1, '取消移除時紀錄保留');
  page.once('dialog',dialog=>dialog.accept()); await page.getByRole('button',{name:'移除 '+filename,exact:true}).click(); await idle();
  check(Number(await page.locator('#history-count').innerText())===baseline && (await page.request.get(local(record.image_url))).status()===404, '確認移除只刪指定紀錄與暫存圖片');
  await page.locator('#history-search').fill('');
  await page.route('**/api/ballots',route=>route.fulfill({json:{ballots:[]}})); await recover();
  check(await page.locator('#empty-preview').isVisible() && await page.locator('#export-zip').isDisabled() && await page.locator('#open-review').isDisabled(), '零筆狀態清除預覽並停用相關按鈕');
  await page.unroute('**/api/ballots'); await recover();
  check(errors.length===0, '操作流程無未處理JavaScript例外');
  page.off('pageerror',pageError);
  await page.evaluate(result=>{window.__ballotResilienceResult=result;}, {passed:checks.length,checks});
  return {passed:checks.length,checks};
}
