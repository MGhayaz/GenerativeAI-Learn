import pytest
from google.genai import types

from models import schemas

ARGS = [
    schemas.ListFilesArgs, schemas.ReadFileArgs, schemas.WriteFileArgs,
    schemas.EditFileArgs, schemas.DeletePathArgs, schemas.EndSessionArgs,schemas.WebSearchArgs,
]


@pytest.mark.parametrize("model", ARGS)
def test_schema_is_accepted_by_gemini_function_declaration(model):
    types.FunctionDeclaration(
        name="t", description="d", parameters=model.model_json_schema()
    )