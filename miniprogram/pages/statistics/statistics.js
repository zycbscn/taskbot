const api = require('../../utils/api')

Page({
  data: {
    loading: true,
    rows: [],
    summary: null,
    date: ''
  },

  onLoad() {
    this.loadStatistics()
  },

  onPullDownRefresh() {
    this.loadStatistics().then(() => wx.stopPullDownRefresh())
  },

  async loadStatistics() {
    this.setData({ loading: true })
    try {
      const data = await api.getStatistics()
      this.setData({
        rows: data.rows || [],
        summary: data.summary || null,
        date: data.date || '',
        loading: false
      })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: e.message, icon: 'none' })
    }
  }
})
