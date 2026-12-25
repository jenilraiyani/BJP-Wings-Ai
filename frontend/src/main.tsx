import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router-dom'
import { FeedbackProvider } from '@/contexts/FeedbackContext'
import { AppLayout } from '@/layouts/AppLayout'
import { ConnectionsPage } from '@/pages/ConnectionsPage'
import { DashboardPage } from '@/pages/DashboardPage'
import { DatasetsPage } from '@/pages/DatasetsPage'
import { EvaluationPage } from '@/pages/EvaluationPage'
import { HistoryPage } from '@/pages/HistoryPage'
import { ModelsPage } from '@/pages/ModelsPage'
import { ProjectsPage } from '@/pages/ProjectsPage'
import { PromptsPage } from '@/pages/PromptsPage'
import { SchemaPage } from '@/pages/SchemaPage'
import { StudioPage } from '@/pages/StudioPage'
import { TrainingPage } from '@/pages/TrainingPage'
import './index.css'

const client = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 5000, refetchOnWindowFocus: false } } })

const router = createBrowserRouter([
  { path: '/', element: <ProjectsPage /> },
  {
    path: '/p/:projectId',
    element: <AppLayout />,
    children: [
      { index: true, element: <Navigate to="studio" replace /> },
      { path: 'studio', element: <StudioPage /> },
      { path: 'dashboard', element: <DashboardPage /> },
      { path: 'history', element: <HistoryPage /> },
      { path: 'connections', element: <ConnectionsPage /> },
      { path: 'schema', element: <SchemaPage /> },
      { path: 'prompts', element: <PromptsPage /> },
      { path: 'models', element: <ModelsPage /> },
      { path: 'datasets', element: <DatasetsPage /> },
      { path: 'training', element: <TrainingPage /> },
      { path: 'evaluation', element: <EvaluationPage /> },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <FeedbackProvider><RouterProvider router={router} /></FeedbackProvider>
    </QueryClientProvider>
  </StrictMode>,
)
