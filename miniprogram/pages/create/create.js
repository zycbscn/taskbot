const api = require('../../utils/api')

Page({
  data: {
    title: '',
    source: '',
    category: '',
    due_date: '',
    fields: [],
    extraValues: {}
  },

  onLoad() {
    this.loadFields()
  },

  async loadFields() {
    try {
      const fields = await api.getFields()
      const editable = fields.filter(f => !f.readonly && f.key !== 'progress_log'
        && f.key !== 'title' && f.key !== 'source' && f.key !== 'category' && f.key !== 'due_date')
      this.setData({ fields: editable })
    } catch (e) {
      console.error('加载字段失败', e)
    }
  },

  onTitleInput(e) { this.setData({ title: e.detail.value }) },
  onSourceInput(e) { this.setData({ source: e.detail.value }) },
  onCategoryInput(e) { this.setData({ category: e.detail.value }) },
  onDueDateChange(e) { this.setData({ due_date: e.detail.value }) },
  onExtraInput(e) {
    const key = e.currentTarget.dataset.key
    const extraValues = { ...this.data.extraValues }
    extraValues[key] = e.detail.value
    this.setData({ extraValues })
  },

  async onSubmit() {
    if (!this.data.title.trim()) {
      wx.showToast({ title: '请输入任务内容', icon: 'none' })
      return
    }

    const data = {
      title: this.data.title.trim(),
      source: this.data.source.trim(),
      category: this.data.category.trim(),
      due_date: this.data.due_date
    }

    for (const [key, value] of Object.entries(this.data.extraValues)) {
      if (value && value.trim()) {
        data[key] = value.trim()
      }
    }

    try {
      wx.showLoading({ title: '创建中...' })
      const result = await api.createTask(data)
      wx.hideLoading()
      wx.showToast({ title: `任务 #${result.id} 已创建`, icon: 'success' })
      setTimeout(() => wx.navigateBack(), 1500)
    } catch (e) {
      wx.hideLoading()
      wx.showToast({ title: e.message, icon: 'none' })
    }
  }
})
