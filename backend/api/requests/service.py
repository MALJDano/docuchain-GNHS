from api.requests import repository


def get_requests():
  requests = repository.get_all()

  for request in requests:
      request["academic_year"] = (
          f'{request["academic_year_start"]} - '
          f'{request["academic_year_end"]}'
      )

  return requests