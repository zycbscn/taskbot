const api = require('../../utils/api')

// 订阅消息模板ID（需要在微信公众平台配置）
const SUBSCRIBE_TEMPLATE_ID = 'YOUR_TEMPLATE_ID_HERE'

Page({
  data: {
    currentTab: 'pending',
    tasks: [],
    loading: true,
    fields: [],
    subscribed: false
  },

  onLoad() {
    this.loadFields()
    this.checkSubscribeStatus()
  },

  onShow() {
    this.loadTasks()
  },

  onPullDownRefresh() {
    this.loadTasks().then(() => wx.stopPullDownRefresh())
  },

  checkSubscribeStatus() {
    const subscribed = wx.getStorageSync('subscribed')
    this.setData({ subscribed: !!subscribed })
  },

  async onSubscribe() {
    wx.requestSubscribeMessage({
      tmplIds: [SUBSCRIBE_TEMPLATE_ID],
      success: async (res) => {
        if (res[SUBSCRIBE_TEMPLATE_ID] === 'accept') {
          // 用户同意订阅
          try {
            await api.addSubscribeUser(SUBSCRIBE_TEMPLATE_ID)
            wx.setStorageSync('subscribed', true)
            this.setData({ subscribed: true })
            wx.showToast({ title: '订阅成功', icon: 'success' })
          } catch (e) {
            wx.showToast({ title: '订阅失败: ' + e.message, icon: 'none' })
          }
        } else {
          wx.showToast({ title: '您已取消订阅', icon: 'none' })
        }
      },
      fail: (err) => {
        console.error('订阅失败', err)
        wx.showToast({ title: '订阅失败', icon: 'none' })
      }
    })
  },

  async loadFields() {
    try {
      const fields = await api.getFields()
      this.setData({ fields })
    } catch (e) {
      console.error('加载字段失败', e)
    }
  },

  async loadTasks() {
    this.setData({ loading: true })
    try {
      const tasks = await api.getTasks(this.data.currentTab)
      this.setData({ tasks, loading: false })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: e.message, icon: 'none' })
    }
  },

  switchTab(e) {
    const tab = e.currentTarget.dataset.tab
    if (tab === this.data.currentTab) return
    this.setData({ currentTab: tab })
    this.loadTasks()
  },

  goDetail(e) {
    const id = e.currentTarget.dataset.id
    wx.navigateTo({ url: `/pages/detail/detail?id=${id}` })
  },

  goCreate() {
    wx.navigateTo({ url: '/pages/create/create' })
  },

  goStatistics() {
    wx.navigateTo({ url: '/pages/statistics/statistics' })
  },

  async onMarkDone(e) {
    const id = e.currentTarget.dataset.id
    const title = e.currentTarget.dataset.title || ''
    wx.showModal({
      title: '确认完成',
      content: `确定完成任务「${title}」？`,
      success: async (res) => {
        if (!res.confirm) return
        try {
          await api.markDone(id)
          wx.showToast({ title: '已完成', icon: 'success' })
          this.loadTasks()
        } catch (e) {
          wx.showToast({ title: e.message, icon: 'none' })
        }
      }
    })
  },

  async onMarkCancel(e) {
    const id = e.currentTarget.dataset.id
    const title = e.currentTarget.dataset.title || ''
    wx.showModal({
      title: '确认关闭',
      content: `确定关闭任务「${title}」？`,
      success: async (res) => {
        if (!res.confirm) return
        try {
          await api.markCancelled(id)
          wx.showToast({ title: '已关闭', icon: 'success' })
          this.loadTasks()
        } catch (e) {
          wx.showToast({ title: e.message, icon: 'none' })
        }
      }
    })
  },

  async onDelete(e) {
    const id = e.currentTarget.dataset.id
    const title = e.currentTarget.dataset.title || ''
    wx.showModal({
      title: '确认删除',
      content: `确定删除任务「${title}」？删除后不可恢复。`,
      confirmColor: '#f56c6c',
      success: async (res) => {
        if (!res.confirm) return
        try {
          await api.deleteTask(id)
          wx.showToast({ title: '已删除', icon: 'success' })
          this.loadTasks()
        } catch (e) {
          wx.showToast({ title: e.message, icon: 'none' })
        }
      }
    })
  },

  getStatusText(status) {
    const map = { pending: '进行中', done: '已完成', cancelled: '已关闭' }
    return map[status] || status
  }
})
