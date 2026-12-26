// Mac/.NET 8 stand-in for System.Web's JavaScriptSerializer, which only exists on .NET Framework.
// Lets KeyJaya's original Configuration.cs compile unchanged.
namespace System.Web.Script.Serialization
{
    public class JavaScriptSerializer
    {
        static readonly System.Text.Json.JsonSerializerOptions Options = new System.Text.Json.JsonSerializerOptions
        {
            Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
        };
        public string Serialize(object value) => System.Text.Json.JsonSerializer.Serialize(value, Options);
        public T Deserialize<T>(string input) => System.Text.Json.JsonSerializer.Deserialize<T>(input);
    }
}
