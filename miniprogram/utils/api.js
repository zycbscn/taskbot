const app = getApp()

function request(url, options = {}) {
  return new Promise((resolve, reject) => {
    const token = app.globalData.token
    if (!token && !url.includes('/api/mini/login')) {
      app.login()
      reject(new Error('未登录'))
      return
    }

    wx.request({
      url: `${app.globalData.baseUrl}${url}`,
      method: options.method || 'GET',
      data: options.data || {},
      header: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`,
        ...(options.header || {})
      },
      success(res) {
        if (res.statusCode === 401) {
          wx.removeStorageSync('token')
          app.globalData.token = ''
          app.login()
          reject(new Error('登录已过期，请重新进入'))
          return
        }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data)
        } else {
          const msg = (res.data && res.data.detail) || res.statusText || '请求失败'
          reject(new Error(msg))
        }
      },
      fail(err) {
        reject(new Error(err.errMsg || '网络错误'))
      }
    })
  })
}

function getTasks(status = 'pending') {
  return request(`/api/mini/tasks?status=${status}`)
}

function createTask(data) {
  return request('/api/mini/tasks', { method: 'POST', data })
}

function updateTask(taskId, key, value) {
  return request(`/api/mini/tasks/${taskId}`, {
    method: 'PUT',
    data: { key, value }
  })
}

function deleteTask(taskId) {
  return request(`/api/mini/tasks/${taskId}`, { method: 'DELETE' })
}

function markDone(taskId) {
  return request(`/api/mini/tasks/${taskId}/done`, { method: 'POST' })
}

function markCancelled(taskId) {
  return request(`/api/mini/tasks/${taskId}/cancel`, { method: 'POST' })
}

function getFields() {
  return request('/api/mini/fields')
}

function getStatistics() {
  return request('/api/mini/statistics')
}

function getReport() {
  return request('/api/mini/report')
}

function addSubscribeUser(templateId) {
  return request('/api/wx-subscribe/users', {
    method: 'POST',
    data: { template_id: templateId }
  })
}

module.exports = {
  request,
  getTasks,
  createTask,
  updateTask,
  deleteTask,
  markDone,
  markCancelled,
  getFields,
  getStatistics,
  getReport,
  addSubscribeUser
}
