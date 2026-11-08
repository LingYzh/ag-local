using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;

public static class AGDeviceCertificates {
    static byte[] Length(int n) {
        if (n < 128) return new byte[] { (byte)n };
        byte[] tmp = BitConverter.GetBytes(n); Array.Reverse(tmp);
        int i = 0; while (i < 3 && tmp[i] == 0) i++;
        return new byte[] { (byte)(0x80 | (4-i)) }.Concat(tmp.Skip(i)).ToArray();
    }
    static byte[] Tlv(byte tag, byte[] value) { return new byte[]{tag}.Concat(Length(value.Length)).Concat(value).ToArray(); }
    static byte[] Integer(byte[] value) {
        int i=0; while(i<value.Length-1 && value[i]==0) i++;
        byte[] v=value.Skip(i).ToArray();
        if ((v[0]&0x80)!=0) v=new byte[]{0}.Concat(v).ToArray();
        return Tlv(2,v);
    }
    static byte[] PrivateDer(RSAParameters p) {
        return Tlv(0x30, new byte[]{2,1,0}.Concat(Integer(p.Modulus)).Concat(Integer(p.Exponent)).Concat(Integer(p.D))
            .Concat(Integer(p.P)).Concat(Integer(p.Q)).Concat(Integer(p.DP)).Concat(Integer(p.DQ)).Concat(Integer(p.InverseQ)).ToArray());
    }
    static string Pem(string label, byte[] bytes) {
        string s=Convert.ToBase64String(bytes); var b=new StringBuilder("-----BEGIN "+label+"-----\n");
        for(int i=0;i<s.Length;i+=64) b.Append(s.Substring(i,Math.Min(64,s.Length-i))).Append('\n');
        return b.Append("-----END "+label+"-----\n").ToString();
    }
    static void WriteNew(string path, byte[] bytes) {
        using(var f=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None)) { f.Write(bytes,0,bytes.Length); f.Flush(true); }
    }
    public static void Create(string directory,string prefix,string host) {
        using(var rsa=new RSACng(3072)) {
            var request=new CertificateRequest("CN="+host,rsa,HashAlgorithmName.SHA256,RSASignaturePadding.Pkcs1);
            request.CertificateExtensions.Add(new X509BasicConstraintsExtension(false,false,0,true));
            var oids=new OidCollection(); oids.Add(new Oid("1.3.6.1.5.5.7.3.1"));
            request.CertificateExtensions.Add(new X509EnhancedKeyUsageExtension(oids,false));
            var san=new SubjectAlternativeNameBuilder(); san.AddDnsName(host); request.CertificateExtensions.Add(san.Build());
            using(var cert=request.CreateSelfSigned(DateTimeOffset.UtcNow.AddMinutes(-5),DateTimeOffset.UtcNow.AddDays(365))) {
                byte[] raw=cert.Export(X509ContentType.Cert), key=PrivateDer(rsa.ExportParameters(true));
                WriteNew(Path.Combine(directory,prefix+"-cert.der"),raw);
                WriteNew(Path.Combine(directory,prefix+"-cert.pem"),Encoding.ASCII.GetBytes(Pem("CERTIFICATE",raw)));
                WriteNew(Path.Combine(directory,prefix+"-key.pem"),Encoding.ASCII.GetBytes(Pem("RSA PRIVATE KEY",key)));
                Array.Clear(key,0,key.Length);
            }
        }
    }
    sealed class Reader {
        readonly byte[] b; public int Position; public Reader(byte[] data){b=data;}
        public byte[] Read(byte tag) {
            if(Position>=b.Length||b[Position++]!=tag||Position>=b.Length) throw new InvalidDataException();
            int n=b[Position++]; if((n&128)!=0){int c=n&127;if(c==0||c>4||Position+c>b.Length||b[Position]==0)throw new InvalidDataException();n=0;for(int i=0;i<c;i++)n=checked(n*256+b[Position++]);if(n<128)throw new InvalidDataException();}
            if(n<0||n>b.Length-Position)throw new InvalidDataException();byte[] v=new byte[n];Buffer.BlockCopy(b,Position,v,0,n);Position+=n;return v;
        }
        public bool End {get{return Position==b.Length;}}
    }
    static byte[] Positive(Reader r) {
        byte[] v=r.Read(2); if(v.Length==0||(v[0]&128)!=0||(v.Length>1&&v[0]==0&&(v[1]&128)==0))throw new InvalidDataException();
        return v.Length>1&&v[0]==0?v.Skip(1).ToArray():v;
    }
    static byte[] Unpem(string path,string label) {
        string value=File.ReadAllText(path,Encoding.ASCII), start="-----BEGIN "+label+"-----", end="-----END "+label+"-----";
        if(!value.StartsWith(start+"\n")||!value.EndsWith(end+"\n"))throw new InvalidDataException();
        string body=value.Substring(start.Length+1,value.Length-start.Length-end.Length-2);
        if(body.Any(c=>!(char.IsLetterOrDigit(c)||c=='+'||c=='/'||c=='='||c=='\n')))throw new InvalidDataException();
        return Convert.FromBase64String(body.Replace("\n",""));
    }
    static RSAParameters ReadPrivate(byte[] der) {
        var outer=new Reader(der);var r=new Reader(outer.Read(0x30));if(!outer.End||!Positive(r).SequenceEqual(new byte[]{0}))throw new InvalidDataException();
        var p=new RSAParameters {Modulus=Positive(r),Exponent=Positive(r),D=Positive(r),P=Positive(r),Q=Positive(r),DP=Positive(r),DQ=Positive(r),InverseQ=Positive(r)};
        if(!r.End||p.Modulus.Length!=384)throw new InvalidDataException();
        p.D=Pad(p.D,384);p.P=Pad(p.P,192);p.Q=Pad(p.Q,192);
        p.DP=Pad(p.DP,192);p.DQ=Pad(p.DQ,192);p.InverseQ=Pad(p.InverseQ,192);
        return p;
    }
    static byte[] Pad(byte[] value,int size) {
        if(value.Length>size)throw new InvalidDataException();
        if(value.Length==size)return value;
        byte[] result=new byte[size];Buffer.BlockCopy(value,0,result,size-value.Length,value.Length);return result;
    }
    static void Signature(byte[] raw,RSA publicKey) {
        var outer=new Reader(raw);byte[] seq=outer.Read(0x30);if(!outer.End)throw new InvalidDataException();
        var r=new Reader(seq);int before=r.Position;r.Read(0x30);int after=r.Position;byte[] signed=seq.Skip(before).Take(after-before).ToArray();
        byte[] algorithm=r.Read(0x30);var a=new Reader(algorithm);byte[] oid=a.Read(6);
        if(!oid.SequenceEqual(new byte[]{0x2a,0x86,0x48,0x86,0xf7,0x0d,1,1,0x0b}))throw new InvalidDataException();
        byte[] sig=r.Read(3);if(!r.End||sig.Length<2||sig[0]!=0||!publicKey.VerifyData(signed,sig.Skip(1).ToArray(),HashAlgorithmName.SHA256,RSASignaturePadding.Pkcs1))throw new InvalidDataException();
    }
    public static string[] Verify(string directory,string prefix,string host) {
        byte[] raw=File.ReadAllBytes(Path.Combine(directory,prefix+"-cert.der"));
        if(!raw.SequenceEqual(Unpem(Path.Combine(directory,prefix+"-cert.pem"),"CERTIFICATE")))throw new InvalidDataException();
        using(var cert=new X509Certificate2(raw)) using(var pub=cert.GetRSAPublicKey()) using(var priv=new RSACng()) {
            if(pub==null||pub.KeySize!=3072||cert.Subject!="CN="+host||cert.Issuer!=cert.Subject||cert.SignatureAlgorithm.Value!="1.2.840.113549.1.1.11")throw new InvalidDataException();
            if(cert.NotBefore.ToUniversalTime()>DateTime.UtcNow||cert.NotAfter.ToUniversalTime()<=DateTime.UtcNow||cert.NotAfter.ToUniversalTime()-cert.NotBefore.ToUniversalTime()>TimeSpan.FromDays(366))throw new InvalidDataException();
            if(cert.Extensions.Count!=3)throw new InvalidDataException();
            var basic=cert.Extensions.Cast<X509Extension>().Single(e=>e.Oid.Value=="2.5.29.19");
            var bc=new X509BasicConstraintsExtension(basic,basic.Critical);if(!bc.Critical||bc.CertificateAuthority||bc.HasPathLengthConstraint)throw new InvalidDataException();
            var ext=cert.Extensions.Cast<X509Extension>().Single(e=>e.Oid.Value=="2.5.29.37");var eku=new X509EnhancedKeyUsageExtension(ext,ext.Critical);
            if(eku.EnhancedKeyUsages.Count!=1||eku.EnhancedKeyUsages[0].Value!="1.3.6.1.5.5.7.3.1")throw new InvalidDataException();
            var san=cert.Extensions.Cast<X509Extension>().Single(e=>e.Oid.Value=="2.5.29.17");byte[] expected=Tlv(0x30,Tlv(0x82,Encoding.ASCII.GetBytes(host)));
            if(!san.RawData.SequenceEqual(expected))throw new InvalidDataException();
            Signature(raw,pub); priv.ImportParameters(ReadPrivate(Unpem(Path.Combine(directory,prefix+"-key.pem"),"RSA PRIVATE KEY")));
            byte[] challenge=Encoding.ASCII.GetBytes("AGLocal device key verification v1");
            if(!pub.VerifyData(challenge,priv.SignData(challenge,HashAlgorithmName.SHA256,RSASignaturePadding.Pkcs1),HashAlgorithmName.SHA256,RSASignaturePadding.Pkcs1))throw new InvalidDataException();
            return new[]{cert.Thumbprint,cert.NotBefore.ToUniversalTime().ToString("o"),cert.NotAfter.ToUniversalTime().ToString("o")};
        }
    }
}
