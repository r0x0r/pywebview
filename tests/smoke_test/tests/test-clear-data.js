// webview.clear_data() driven through api.data (see DataAPI in main.py). This suite runs last:
// it removes the cookies of the other suites, and on Qt the page cannot load anything after the
// cache is cleared until it is reloaded.
describe('Clear data tests', function() {
    let info;

    before(async function() {
        info = await window.pywebview.api.win.info();
    });

    it('clear_data(COOKIES) removes cookies and keeps local storage', async function() {
        const result = await window.pywebview.api.data.cookies();
        expect(result.cookies).to.be.an('array').that.is.empty;
        expect(result.document_cookie).to.equal('');
        expect(result.storage).to.equal('kept');
    });

    it('clear_data(STORAGE) removes local storage', async function() {
        // Qt cannot remove web storage, and Android cannot open a second window to check it
        if (testUtils.isAndroid(info) || info.renderer === 'qtwebengine') this.skip();
        const result = await window.pywebview.api.data.storage();
        expect(result.storage).to.be.null;
    });

    it('clear_data(CACHE) removes cached responses', async function() {
        // Android cannot open a second window to check it
        if (testUtils.isAndroid(info)) this.skip();
        const result = await window.pywebview.api.data.cache();
        // The resource is cached, so a change on the server is not seen until the cache is cleared
        expect(result.cached).to.equal(result.first);
        expect(result.after_clear).to.not.equal(result.first);
    });
});
