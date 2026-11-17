App({
  globalData: {
    token: '',
    baseUrl: 'https://nas.zycbs.top'
  },
  onLaunch() {
    const token = wx.getStorageSync('token')
    if (token) {
      this.globalData.token = token
    } else {
      this.login()
    }
  },
  login() {
    wx.login({
      success: (res) => {
        if (res.code) {
          wx.request({
            url: `${this.globalData.baseUrl}/api/mini/login`,
            method: 'POST',
            data: { code: res.code },
            success: (resp) => {
              if (resp.data && resp.data.token) {
                this.globalData.token = resp.data.token
                wx.setStorageSync('token', resp.data.token)
              }
            },
            fail: (err) => {
              console.error('登录失败', err)
            }
          })
        }
      }
    })
  }
})
