import axios from 'axios'

const API_BASE = 'http://localhost:8000'

const api = axios.create({
  baseURL: API_BASE,
  headers: {
    'Content-Type': 'application/json',
  },
})

// Sessions API
export const createSession = async (title = 'New chat') => {
  const response = await api.post('/sessions', { title })
  return response.data
}

export const listSessions = async () => {
  const response = await api.get('/sessions')
  return response.data
}

export const getSessionMessages = async (sessionId) => {
  const response = await api.get(`/sessions/${sessionId}/messages`)
  return response.data
}

// Cleaning API
export const cleanText = async (text, sessionId, inputType = 'auto') => {
  const response = await api.post('/clean/text', {
    session_id: sessionId,
    input_type: inputType,
    text: text,
  })
  return response.data
}

export const cleanFile = async (file, sessionId) => {
  const formData = new FormData()
  formData.append('file', file)
  if (sessionId) {
    formData.append('session_id', sessionId)
  }
  formData.append('input_type', 'pdf')

  const response = await api.post('/clean/file', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  })
  return response.data
}

export default api
