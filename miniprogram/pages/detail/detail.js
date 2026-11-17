const api = require('../../utils/api')

Page({
  data: {
    task: null,
    fields: [],
    loading: true,
    editingField: '',
    editValue: ''
  },

  onLoad(options) {
    this.taskId = options.id
    this.loadFields()
    this.loadTask()
  },

  async loadFields() {
    try {
      const fields = await api.getFields()
      this.setData({ fields })
    } catch (e) {
      console.error('加载字段失败', e)
    }
  },

  async loadTask() {
    this.setData({ loading: true })
    try {
      const tasks = await api.getTasks('all')
      const task = tasks.find(t => String(t._id) === String(this.taskId))
      if (!task) {
        wx.showToast({ title: '任务不存在', icon: 'none' })
        setTimeout(() => wx.navigateBack(), 1500)
        return
      }
      this.setData({ task, loading: false })
      wx.setNavigationBarTitle({ title: `#${task.id} ${task.title}` })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: e.message, icon: 'none' })
    }
  },

  startEdit(e) {
    const key = e.currentTarget.dataset.key
    const task = this.data.task
    const value = task[key] || ''
    this.setData({ editingField: key, editValue: value === '—' ? '' : value })
  },

  onEditInput(e) {
    this.setData({ editValue: e.detail.value })
  },

  async saveEdit() {
    const { editingField, editValue, task } = this.data
    if (!editingField) return

    try {
      wx.showLoading({ title: '保存中...' })
      await api.updateTask(task._id, editingField, editValue)
      wx.hideLoading()
      this.setData({ editingField: '', editValue: '' })
      wx.showToast({ title: '已保存', icon: 'success' })
      this.loadTask()
    } catch (e) {
      wx.hideLoading()
      wx.showToast({ title: e.message, icon: 'none' })
    }
  },

  cancelEdit() {
    this.setData({ editingField: '', editValue: '' })
  },

  async onMarkDone() {
    const task = this.data.task
    wx.showModal({
      title: '确认完成',
      content: `确定完成任务「${task.title}」？`,
      success: async (res) => {
        if (!res.confirm) return
        try {
          await api.markDone(task._id)
          wx.showToast({ title: '已完成', icon: 'success' })
          this.loadTask()
        } catch (e) {
          wx.showToast({ title: e.message, icon: 'none' })
        }
      }
    })
  },

  async onMarkCancel() {
    const task = this.data.task
    wx.showModal({
      title: '确认关闭',
      content: `确定关闭任务「${task.title}」？`,
      success: async (res) => {
        if (!res.confirm) return
        try {
          await api.markCancelled(task._id)
          wx.showToast({ title: '已关闭', icon: 'success' })
          this.loadTask()
        } catch (e) {
          wx.showToast({ title: e.message, icon: 'none' })
        }
      }
    })
  },

  async onDelete() {
    const task = this.data.task
    wx.showModal({
      title: '确认删除',
      content: `确定删除任务「${task.title}」？删除后不可恢复。`,
      confirmColor: '#f56c6c',
      success: async (res) => {
        if (!res.confirm) return
        try {
          await api.deleteTask(task._id)
          wx.showToast({ title: '已删除', icon: 'success' })
          setTimeout(() => wx.navigateBack(), 1500)
        } catch (e) {
          wx.showToast({ title: e.message, icon: 'none' })
        }
      }
    })
  }
})
